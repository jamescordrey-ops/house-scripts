#!/usr/bin/env python3
"""hnode: client CLI for the house node network.

Config at ~/.housenode/client.json (or $HOUSENODE_CLIENT):
  {"agent": "five", "token": "<token>",
   "nodes": {"pc": "http://100.64.0.1:8910", ...},
   "direct_nodes": {...}}   # optional: addresses nodes use between
                            # themselves (fetch source), when "nodes"
                            # holds client-only forwards

Usage:
  hnode health <node>
  hnode info <node>
  hnode run <node> -- <argv...>        or: hnode run <node> -c "shell string"
  hnode job-start <node> -c "shell string"
  hnode job <node> <job-id>
  hnode jobs <node>
  hnode get <node> <remote-path> <local-path>
  hnode put <node> <local-path> <remote-path>
  hnode fetch <src-node> <src-path> <dst-node> <dst-path>
  hnode service <node> <unit> <action> [--system]
  hnode delete <node> <remote-path>
  hnode view <node> <local-file>       save the node's current desktop frame
  hnode input <node> '<json actions>'  e.g. '[{"do":"move_rel","dx":80,"dy":0}]'
"""

import argparse
import base64
import json
import os
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CHUNK = 4 * 1024 * 1024


def load_config() -> dict:
    path = Path(
        os.environ.get("HOUSENODE_CLIENT", Path.home() / ".housenode/client.json")
    )
    return json.loads(path.read_text())


CONFIG = {}


def open_request(node: str, method: str, route: str, body=None,
                 timeout: int = 130):
    base = CONFIG["nodes"][node].rstrip("/")
    data = json.dumps(body).encode() if body is not None else None
    headers = {"X-House-Token": CONFIG["token"]}
    if data:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        base + route, data=data, headers=headers, method=method
    )
    return urllib.request.urlopen(req, timeout=timeout)


def request(node: str, method: str, route: str, body=None, timeout: int = 130,
            retries: int = 1) -> dict:
    last_error = None
    for attempt in range(retries + 1):
        try:
            with open_request(node, method, route, body, timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:500]
            raise SystemExit(f"node {node} said {exc.code}: {detail}")
        except OSError as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise SystemExit(f"cannot reach node {node}: {last_error}")


def request_raw(node: str, route: str, timeout: int = 130):
    try:
        with open_request(node, "GET", route, None, timeout) as response:
            return response.read(), dict(response.headers.items())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:500]
        raise SystemExit(f"node {node} said {exc.code}: {detail}")
    except OSError as exc:
        raise SystemExit(f"cannot reach node {node}: {exc}")


def print_json(payload: dict) -> None:
    print(json.dumps(payload, indent=1))


def cmd_run(args, shell_text=None) -> int:
    spec = {"cmd": shell_text} if shell_text else {"argv": args.argv}
    result = request(args.node, "POST", "/run", spec, timeout=920)
    sys.stdout.write(result["stdout"])
    sys.stderr.write(result["stderr"])
    return int(result["rc"])


def _ensure_state_dir(directory: Path) -> None:
    """Mirror housenode.ensure_state_dir for the standalone CLI."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(directory, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid():
            raise PermissionError(f"house state directory has another owner: {directory}")
        if stat.S_IMODE(info.st_mode) != 0o700:
            # Repair even a mode-000 directory through the opened inode.
            os.chmod(f"/proc/self/fd/{fd}", 0o700)
    finally:
        os.close(fd)


def _prepare_output(local: Path) -> Path:
    directory = local.parent.resolve()
    output = directory / local.name
    state = Path(os.environ.get(
        "HOUSENODE_HOME", Path.home() / ".local/share/housenode"))
    resolved_state = state.resolve()
    resolved_output = output.resolve()
    if resolved_output == resolved_state:
        raise SystemExit(f"refusing to write to the house state root: {state}")
    if resolved_output.is_relative_to(resolved_state):
        _ensure_state_dir(state)
    elif directory.is_relative_to(resolved_state):
        # An outside destination can be reached from inside by a symlink or
        # a final '..'. Neither needs a parent created under the state root.
        return output
    directory.mkdir(parents=True, exist_ok=True)
    return output


def cmd_get(args) -> int:
    local = Path(args.local)
    output = _prepare_output(local)
    target = output.resolve()
    offset = 0
    # Stream into a temp file beside the target and move it into place only
    # once the transfer completes. A transfer that fails partway (node drops,
    # empty chunk) must not destroy the file already sitting at the target.
    fd, tmp_name = tempfile.mkstemp(
        dir=target.parent, prefix=target.name + ".", suffix=".part")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out:
            while True:
                route = (
                    f"/file/read?path={urllib.parse.quote(args.remote)}"
                    f"&offset={offset}&length={CHUNK}&raw=1"
                )
                data, headers = request_raw(args.node, route, timeout=120)
                out.write(data)
                offset += len(data)
                if headers.get("X-Eof") == "1":
                    break
                if not data:
                    raise SystemExit("node sent an empty non-final chunk")
        if target.exists():
            os.chmod(tmp, stat.S_IMODE(target.stat().st_mode))
        os.replace(tmp, target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    print(f"wrote {local} ({offset} bytes)")
    return 0


def cmd_put(args) -> int:
    local = Path(args.local)
    offset = 0
    with local.open("rb") as fh:
        while True:
            data = fh.read(CHUNK)
            spec = {
                "path": args.remote,
                "content_b64": base64.b64encode(data).decode(),
                "append": offset > 0,
            }
            result = request(args.node, "POST", "/file/write", spec, timeout=120)
            offset += len(data)
            if len(data) < CHUNK:
                break
    print(f"wrote {result['path']} ({result['size']} bytes)")
    return 0


def cmd_view(args) -> int:
    data, headers = request_raw(args.node, "/view/frame", timeout=60)
    local = Path(args.local)
    output = _prepare_output(local)
    output.write_bytes(data)
    source = next((v for k, v in headers.items()
                   if k.lower() == "x-frame-source"), "?")
    print(f"wrote {local} ({len(data)} bytes, source: {source})")
    return 0


def main() -> int:
    global CONFIG
    parser = argparse.ArgumentParser(prog="hnode")
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("health", "info", "jobs"):
        p = sub.add_parser(name)
        p.add_argument("node")

    p = sub.add_parser("run")
    p.add_argument("node")
    p.add_argument("-c", dest="shell", default=None)
    p.add_argument("argv", nargs="*")

    p = sub.add_parser("job-start")
    p.add_argument("node")
    p.add_argument("-c", dest="shell", required=True)

    p = sub.add_parser("job")
    p.add_argument("node")
    p.add_argument("job_id")

    p = sub.add_parser("get")
    p.add_argument("node")
    p.add_argument("remote")
    p.add_argument("local")

    p = sub.add_parser("put")
    p.add_argument("node")
    p.add_argument("local")
    p.add_argument("remote")

    p = sub.add_parser("fetch")
    p.add_argument("src")
    p.add_argument("src_path")
    p.add_argument("dst")
    p.add_argument("dst_path")

    p = sub.add_parser("service")
    p.add_argument("node")
    p.add_argument("unit")
    p.add_argument("action")
    p.add_argument("--system", action="store_true")

    p = sub.add_parser("delete")
    p.add_argument("node")
    p.add_argument("remote")

    p = sub.add_parser("view")
    p.add_argument("node")
    p.add_argument("local")

    p = sub.add_parser("input")
    p.add_argument("node")
    p.add_argument("actions_json")
    p.add_argument("--fast", action="store_true",
                   help="use a 4 ms delay between click and key events")

    p = sub.add_parser("drive")
    p.add_argument("node")
    p.add_argument("spec_json")

    args = parser.parse_args()
    CONFIG = load_config()

    if args.command == "health":
        print_json(request(args.node, "GET", "/health", timeout=15, retries=2))
    elif args.command == "info":
        print_json(request(args.node, "GET", "/info", timeout=15, retries=2))
    elif args.command == "run":
        return cmd_run(args, args.shell)
    elif args.command == "job-start":
        print_json(request(args.node, "POST", "/jobs", {"cmd": args.shell}))
    elif args.command == "job":
        print_json(request(args.node, "GET", f"/jobs/{args.job_id}"))
    elif args.command == "jobs":
        print_json(request(args.node, "GET", "/jobs"))
    elif args.command == "get":
        return cmd_get(args)
    elif args.command == "put":
        return cmd_put(args)
    elif args.command == "fetch":
        source_map = CONFIG.get("direct_nodes") or CONFIG["nodes"]
        spec = {
            "source_base": source_map[args.src],
            "path": args.src_path,
            "dest": args.dst_path,
        }
        print_json(request(args.dst, "POST", "/file/fetch", spec, timeout=900))
    elif args.command == "service":
        spec = {
            "unit": args.unit,
            "action": args.action,
            "scope": "system" if args.system else "user",
        }
        print_json(request(args.node, "POST", "/service", spec))
    elif args.command == "delete":
        print_json(request(args.node, "POST", "/file/delete",
                           {"path": args.remote}))
    elif args.command == "view":
        return cmd_view(args)
    elif args.command == "drive":
        raw = args.spec_json
        if raw.startswith("@"):
            raw = Path(raw[1:]).read_text()
        print_json(request(args.node, "POST", "/drive",
                           json.loads(raw), timeout=660, retries=0))
        return 0
    elif args.command == "input":
        actions = json.loads(args.actions_json)
        if not isinstance(actions, list) or any(
                not isinstance(action, dict) for action in actions):
            parser.error("input actions must be a JSON array of objects")
        spec = {"actions": actions}
        if args.fast:
            spec["fast"] = True
        # An interrupted response may follow a completed click or key press.
        print_json(request(args.node, "POST", "/input",
                           spec, timeout=70, retries=0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
