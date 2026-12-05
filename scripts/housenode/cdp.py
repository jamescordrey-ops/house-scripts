#!/usr/bin/env python3
"""Minimal persistent-tab CDP helper for test batteries (VM side).

  cdp.py new <url>          create a tab, print its target id
  cdp.py eval <id> <js>     evaluate JS in the tab, print JSON result
  cdp.py close <id>         close the tab (Target.closeTarget)

Talks to the VM's SSH-forwarded 127.0.0.1:9222 (pc-chrome-up.sh).
"""
import json
import sys
import time
import urllib.parse
import urllib.request

# The VM keeps its websocket lib in a local venv; add that path
# only where it exists so this module also runs on the PC
# unchanged (Phase 0, 2026-11-09).
import os
_VENV = "/home/hatch/workspace/cdp-venv/lib/python3.12/site-packages"
if os.path.isdir(_VENV):
    sys.path.insert(0, _VENV)
import websocket

BASE = "http://127.0.0.1:9222"


def http(path, method="GET"):
    req = urllib.request.Request(BASE + path, method=method)
    return json.load(urllib.request.urlopen(req, timeout=15))


def connect(ws_url):
    return websocket.create_connection(ws_url, timeout=5,
                                       suppress_origin=True)


def call(ws, method, params=None, timeout=30):
    call.seq = getattr(call, "seq", 0) + 1
    mid = call.seq
    ws.send(json.dumps({"id": mid, "method": method,
                        "params": params or {}}))
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            m = json.loads(ws.recv())
        except websocket.WebSocketTimeoutException:
            continue
        if m.get("id") == mid:
            return m
    raise TimeoutError(method)


def find_target(tid):
    for t in http("/json/list"):
        if t.get("id") == tid:
            return t
    raise SystemExit(f"target not found: {tid}")


def main():
    cmd = sys.argv[1]
    if cmd == "new":
        url = sys.argv[2]
        t = http("/json/new?" + urllib.parse.quote(url, safe=""),
                 method="PUT")
        print(t["id"])
        return
    if cmd == "eval":
        t = find_target(sys.argv[2])
        ws = connect(t["webSocketDebuggerUrl"])
        call(ws, "Runtime.enable")
        m = call(ws, "Runtime.evaluate", {
            "expression": sys.argv[3], "returnByValue": True,
            "awaitPromise": True})
        ws.close()
        result = m.get("result", {}).get("result", {})
        if "exceptionDetails" in m.get("result", {}):
            print(json.dumps({"error": m["result"]["exceptionDetails"]}))
            return
        print(json.dumps(result.get("value")))
        return
    if cmd == "close":
        ver = http("/json/version")
        ws = connect(ver["webSocketDebuggerUrl"])
        m = call(ws, "Target.closeTarget", {"targetId": sys.argv[2]})
        ws.close()
        print(json.dumps(m.get("result")))
        return
    raise SystemExit(f"unknown command {cmd}")


if __name__ == "__main__":
    main()
