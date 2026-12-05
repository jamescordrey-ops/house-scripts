#!/usr/bin/env python3
"""Private Housenode MCP stdio adapter; no listener, shell, or access setup."""
import argparse
import json
from pathlib import Path
import re
import sys

from adapter import make_tools

PROTOCOLS = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
DEFAULT_PROTOCOL = "2025-11-25"
MODERN_PROTOCOL = "2026-07-28"
VERSION_KEY = "io.modelcontextprotocol/protocolVersion"
CAPABILITIES_KEY = "io.modelcontextprotocol/clientCapabilities"
SERVER_INFO_KEY = "io.modelcontextprotocol/serverInfo"
SERVER_NAME = "Six Housenode Pilot"
SERVER_VERSION = "0.1.0"
MAX_REQUEST = 32 * 1024
MAX_RESPONSE = 8 * 1024 * 1024

def error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}

def strict_object(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError("duplicate field")
        obj[k] = v
    return obj

def check_arguments(schema, args):
    if not isinstance(args, dict):
        return False
    properties = schema.get("properties", {})
    if set(args) - properties.keys() or set(schema.get("required", [])) - args.keys():
        return False
    types = {"string": str, "integer": int, "boolean": bool}
    for k, v in args.items():
        s = properties[k]
        if s.get("type") not in types or type(v) is not types[s["type"]]:
            return False
        if "enum" in s and v not in s["enum"]:
            return False
        if isinstance(v, str) and len(v) > s.get("maxLength", 128):
            return False
    return True

def unavailable(block):
    if not isinstance(block, dict) or block.get("type") != "text":
        return False
    try:
        value = json.loads(block.get("text", ""))
    except (TypeError, ValueError):
        return False
    return isinstance(value, dict) and value.get("status") in {"unavailable", "invalid-arguments"}

def annotations(name):
    # Server-side allowlists, not client annotations, enforce capability.
    effectful = ("scratch" in name or "job_start" in name or name.endswith("desktop_test"))
    return {"readOnlyHint": not effectful, "destructiveHint": False,
            "idempotentHint": not effectful, "openWorldHint": False}

class Session:
    def __init__(self, tools):
        self.tools = tools
        self.initialized = False
        self.negotiated = False

    def dispatch(self, req):
        if not isinstance(req, dict) or req.get("jsonrpc") != "2.0":
            return error(None, -32600, "Invalid Request")
        rid = req.get("id")
        method = req.get("method")
        if not isinstance(method, str) or ("id" in req and type(rid) not in (str, int)):
            return error(None, -32600, "Invalid Request")
        params = req.get("params", {})
        if "id" not in req:
            if method == "notifications/initialized" and self.negotiated and isinstance(params, dict):
                self.initialized = True
            # Notifications never invoke a tool or receive a response.
            return None
        if not isinstance(params, dict) and not (method == "server/discover" and params is None):
            return error(rid, -32602, "Invalid params")
        modern = False
        if method != "server/discover":
            meta = params.get("_meta")
            if isinstance(meta, dict) and VERSION_KEY in meta:
                requested = meta[VERSION_KEY]
                if (not isinstance(requested, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", requested)
                        or not isinstance(meta.get(CAPABILITIES_KEY), dict)):
                    return error(rid, -32602, "Invalid protocol metadata")
                if requested != MODERN_PROTOCOL:
                    reply = error(rid, -32022, "Unsupported protocol version")
                    reply["error"]["data"] = {"supported": [MODERN_PROTOCOL], "requested": requested}
                    return reply
                # This selects framing only. It does not authenticate the client
                # or grant any tool or argument outside the existing allowlist.
                modern = True
            elif isinstance(meta, dict) and CAPABILITIES_KEY in meta:
                return error(rid, -32602, "Invalid protocol metadata")
        if method == "server/discover":
            if params is not None and not isinstance(params.get("_meta", {}), dict):
                return error(rid, -32602, "Invalid params")
            # Discovery accepts compatibility probe shapes without selecting a
            # mode for later requests or trusting/echoing any client metadata.
            out = {"resultType": "complete",
                   "supportedVersions": sorted(PROTOCOLS | {MODERN_PROTOCOL}, reverse=True),
                   "capabilities": {"tools": {}},
                   "_meta": {SERVER_INFO_KEY:
                             {"name": SERVER_NAME, "version": SERVER_VERSION}},
                   "ttlMs": 0, "cacheScope": "private"}
        elif method == "initialize" and not modern:
            proposed = params.get("protocolVersion")
            if not isinstance(proposed, str):
                return error(rid, -32602, "Missing protocol version")
            self.negotiated = True
            out = {"protocolVersion": proposed if proposed in PROTOCOLS else DEFAULT_PROTOCOL,
                   "capabilities": {"tools": {}},
                   "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}}
        elif method == "ping":
            out = {}
        elif not modern and not self.initialized and not (method == "tools/list" and self.negotiated):
            return error(rid, -32000, "Initialize the session first")
        elif method == "tools/list":
            if params.get("cursor") is not None:
                return error(rid, -32602, "No more tool pages")
            out = {"tools": [{"name": name, "description": spec[0], "inputSchema": spec[1],
                              "annotations": annotations(name)} for name, spec in sorted(self.tools.items())]}
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments", {})
            if set(params) - {"name", "arguments", "_meta"} or not isinstance(name, str) or name not in self.tools:
                return error(rid, -32602, "Unknown tool")
            _, schema, run = self.tools[name][:3]
            if not check_arguments(schema, args):
                return error(rid, -32602, "Invalid tool arguments")
            try:
                blocks = run(args)
                if not isinstance(blocks, list):
                    raise TypeError
                out = {"content": blocks}
                if any(unavailable(x) for x in blocks):
                    out["isError"] = True
            except Exception:
                # Remote data, paths, credentials and exception bodies never leave here.
                out = {"isError": True, "content": [{"type": "text",
                       "text": "Unavailable: the requested operation did not complete. No automatic retry."}]}
        else:
            return error(rid, -32601, "Method not found")
        if modern:
            out["resultType"] = "complete"
            out["_meta"] = {SERVER_INFO_KEY: {"name": SERVER_NAME, "version": SERVER_VERSION}}
        return {"jsonrpc": "2.0", "id": rid, "result": out}

def serve(tools, source, destination):
    session = Session(tools)
    while True:
        line = source.readline(MAX_REQUEST + 1)
        if not line:
            return
        if len(line) > MAX_REQUEST:
            return  # close rather than parse a chopped command
        try:
            req = json.loads(line, object_pairs_hook=strict_object,
                             parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        except (ValueError, RecursionError):
            reply = error(None, -32700, "Parse error")
        else:
            reply = session.dispatch(req)
        if reply is not None:
            try:
                data = (json.dumps(reply, ensure_ascii=True, allow_nan=False) + "\n").encode()
            except (TypeError, ValueError, RecursionError):
                data = (json.dumps(error(reply.get("id"), -32603, "Internal error")) + "\n").encode()
            if len(data) > MAX_RESPONSE:
                data = (json.dumps(error(reply.get("id"), -32000, "Result too large")) + "\n").encode()
            destination.write(data)
            destination.flush()

def main():
    default = Path.home() / ".config/six-housenode/config.json"
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path, default=default)
    ap.add_argument("--check-config", action="store_true")
    args = ap.parse_args()
    try:
        tools = make_tools(args.config)
        if not tools:
            raise ValueError
    except Exception:
        print("Six Housenode: configuration unavailable or unsafe. No connection attempted.", file=sys.stderr)
        return 2
    if args.check_config:
        print("Local configuration accepted. No MCP tunnel or device was tested.")
        return 0
    serve(tools, sys.stdin.buffer, sys.stdout.buffer)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
