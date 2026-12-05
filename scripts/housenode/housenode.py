#!/usr/bin/env python3
"""House node service: direct agent access to one machine.

One small stdlib-only HTTP service per box. Agents (five, hermes, dsh)
and peer nodes call it over the tailnet/LAN instead of chaining SSH
sessions. Jobs run detached on the box and keep going when a client
disconnects. Deletes go to a quarantine folder, never straight to void.

v0.2 adds: raw (non-base64) file streaming, a live desktop frame
endpoint (KDE spectacle capture), and a mouse/keyboard input channel
(ydotool) so an agent can watch and drive the desktop through the node.

Config (environment):
  HOUSENODE_PORT    listen port (default 8910)
  HOUSENODE_HOME    state dir (default ~/.local/share/housenode)
  HOUSENODE_AGENTS  token file (default ~/.config/housenode/agents.json)
                    JSON shape: {"agents": {"<agent-name>": "<token>"}}
                    Tokens are VALUES, so listing the file's keys shows
                    names only. The old shape, {"tokens": {"<token>":
                    "<agent-name>"}}, is still read (with a warning) so
                    a node keeps working until install.py migrates it.
  HOUSENODE_NAME    display name (default: hostname)
"""

import base64
import json
from capture_hold import writer, status as capture_status, CONTRACT as CAPTURE_CONTRACT
import os
import platform
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

def state_home() -> Path:
    return Path(os.environ.get(
        "HOUSENODE_HOME", Path.home() / ".local/share/housenode"))


VERSION = "0.4.1"
PORT = int(os.environ.get("HOUSENODE_PORT", "8910"))
HOME_DIR = state_home()
AGENTS_FILE = Path(
    os.environ.get(
        "HOUSENODE_AGENTS", Path.home() / ".config/housenode/agents.json"
    )
)
NODE_NAME = os.environ.get("HOUSENODE_NAME", socket.gethostname())
JOBS_DIR = HOME_DIR / "jobs"
QUARANTINE_DIR = HOME_DIR / "quarantine"
AUDIT_LOG = HOME_DIR / "audit.log"
FRAME_FILE = HOME_DIR / "frame.png"
LIVE_FRAME_FILE = HOME_DIR / "frame-live.jpg"
LIVE_META_FILE = HOME_DIR / "liveview.json"
MAX_RUN_SECONDS = 900
MAX_CHUNK = 8 * 1024 * 1024
SERVICE_ACTIONS = {"start", "stop", "restart", "status", "is-active", "is-enabled"}


class Raw:
    """A non-JSON response: raw bytes plus headers."""

    def __init__(self, content_type: str, data: bytes, headers=None):
        self.content_type = content_type
        self.data = data
        self.headers = headers or {}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_state_dir(directory: Path) -> None:
    """Create or repair the private state root before accessing its contents."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(directory, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid():
            raise PermissionError(f"house state directory has another owner: {directory}")
        if stat.S_IMODE(info.st_mode) != 0o700:
            # O_PATH opens even a mode-000 directory. Repair the opened
            # inode through procfs rather than chmod a replaceable pathname.
            os.chmod(f"/proc/self/fd/{fd}", 0o700)
    finally:
        os.close(fd)


def _make_file_parent(directory: Path) -> None:
    if directory.resolve().is_relative_to(HOME_DIR.resolve()):
        ensure_state_dir(HOME_DIR)
    directory.mkdir(parents=True, exist_ok=True)


def parse_agents(data: dict):
    """Turn the agents file into the in-memory lookup {token: agent}.

    Returns (lookup, shape). Shape "agents" is the current file layout
    (agent name -> token); "tokens" is the legacy one (token -> agent
    name), where listing the keys printed every token.
    """
    agents = data.get("agents")
    if isinstance(agents, dict) and agents:
        lookup = {}
        for name, token in agents.items():
            if not isinstance(token, str) or len(token) < 16:
                raise ValueError(f"agent {name}: token missing or too short")
            if token in lookup:
                raise ValueError(
                    f"agents {lookup[token]} and {name} share one token")
            lookup[token] = str(name)
        return lookup, "agents"
    tokens = data.get("tokens")
    if isinstance(tokens, dict) and tokens:
        return {str(t): str(a) for t, a in tokens.items()}, "tokens"
    raise ValueError("agents file has no tokens")


def load_tokens() -> dict:
    lookup, shape = parse_agents(json.loads(AGENTS_FILE.read_text()))
    if shape == "tokens":
        print("housenode: agents file uses the legacy shape (tokens as "
              "keys); run install.py to migrate it", file=sys.stderr)
    return lookup


TOKENS = {}


def node_token() -> str:
    for token, agent in TOKENS.items():
        if agent == "node":
            return token
    raise ValueError("no node token configured")


def audit(agent: str, action: str, detail: str) -> None:
    line = {"ts": now_iso(), "agent": agent, "action": action, "detail": detail}
    try:
        with AUDIT_LOG.open("a") as fh:
            fh.write(json.dumps(line) + "\n")
    except OSError:
        pass


def expand(path_text: str) -> Path:
    return Path(path_text).expanduser().resolve()


# ---------------------------------------------------------------- jobs


def job_dir(job_id: str) -> Path:
    return JOBS_DIR / job_id


def write_job_status(job_id: str, status: dict) -> None:
    (job_dir(job_id) / "status.json").write_text(json.dumps(status, indent=1))


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def reconcile_job(job_id: str) -> dict:
    status = json.loads((job_dir(job_id) / "status.json").read_text())
    if status.get("state") == "running" and not pid_alive(int(status["pid"])):
        status["state"] = "exited"
        status["rc"] = status.get("rc", "unknown")
        status["ended"] = now_iso()
        write_job_status(job_id, status)
    return status


def watch_job(job_id: str, proc: subprocess.Popen) -> None:
    rc = proc.wait()
    try:
        status = json.loads((job_dir(job_id) / "status.json").read_text())
    except (OSError, ValueError):
        status = {"id": job_id}
    status.update({"state": "done", "rc": rc, "ended": now_iso()})
    write_job_status(job_id, status)


def start_job(spec: dict) -> dict:
    job_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    directory = job_dir(job_id)
    ensure_state_dir(HOME_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    argv = spec.get("argv")
    if argv:
        cmd = [str(a) for a in argv]
        summary = " ".join(cmd)[:200]
    else:
        cmd = ["/bin/bash", "-c", str(spec.get("cmd", ""))]
        summary = str(spec.get("cmd", ""))[:200]
    cwd = str(expand(spec["cwd"])) if spec.get("cwd") else str(Path.home())
    out_fh = (directory / "stdout.log").open("ab")
    err_fh = (directory / "stderr.log").open("ab")
    proc = subprocess.Popen(
        cmd, cwd=cwd, stdout=out_fh, stderr=err_fh, start_new_session=True
    )
    status = {
        "id": job_id,
        "pid": proc.pid,
        "state": "running",
        "started": now_iso(),
        "cmd": summary,
        "cwd": cwd,
    }
    write_job_status(job_id, status)
    threading.Thread(target=watch_job, args=(job_id, proc), daemon=True).start()
    return status


# ---------------------------------------------------------------- files


def read_chunk(path_text: str, offset: int, length: int) -> dict:
    path = expand(path_text)
    size = path.stat().st_size
    with path.open("rb") as fh:
        fh.seek(offset)
        data = fh.read(min(length, MAX_CHUNK))
    return {
        "path": str(path),
        "size": size,
        "offset": offset,
        "length": len(data),
        "eof": offset + len(data) >= size,
        "content_b64": base64.b64encode(data).decode(),
    }


def read_chunk_raw(path_text: str, offset: int, length: int) -> Raw:
    path = expand(path_text)
    size = path.stat().st_size
    with path.open("rb") as fh:
        fh.seek(offset)
        data = fh.read(min(length, MAX_CHUNK))
    headers = {
        "X-File-Size": str(size),
        "X-Offset": str(offset),
        "X-Eof": "1" if offset + len(data) >= size else "0",
    }
    return Raw("application/octet-stream", data, headers)


def write_chunk(spec: dict) -> dict:
    path = expand(spec["path"])
    _make_file_parent(path.parent)
    data = base64.b64decode(spec["content_b64"])
    if spec.get("append"):
        with path.open("ab") as fh:
            fh.write(data)
    else:
        tmp = path.with_name(path.name + ".hnode-tmp")
        with tmp.open("wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    return {"path": str(path), "size": path.stat().st_size}


def fetch_from_peer(spec: dict) -> dict:
    """Pull a file straight from a peer node, box to box, raw stream."""
    source_base = str(spec["source_base"]).rstrip("/")
    dest = expand(spec["dest"])
    _make_file_parent(dest.parent)
    tmp = dest.with_name(dest.name + ".hnode-tmp")
    token = node_token()
    started = time.time()
    total = 0
    offset = 0
    with tmp.open("wb") as out:
        while True:
            url = (
                f"{source_base}/file/read?path={urllib.parse.quote(spec['path'])}"
                f"&offset={offset}&length={MAX_CHUNK}&raw=1"
            )
            request = urllib.request.Request(url, headers={"X-House-Token": token})
            with urllib.request.urlopen(request, timeout=120) as response:
                data = response.read()
                eof = response.headers.get("X-Eof") == "1"
            out.write(data)
            total += len(data)
            offset += len(data)
            if eof:
                break
            if not data:
                raise ValueError("peer sent an empty non-final chunk")
    os.replace(tmp, dest)
    seconds = max(time.time() - started, 0.001)
    return {"dest": str(dest), "bytes": total, "seconds": round(seconds, 2),
            "mbps": round(total / seconds / 1_000_000, 2)}


# ---------------------------------------------------------------- desktop


def session_env() -> dict:
    """Environment of the graphical session, for capture and input.

    The node runs as a user service and normally inherits the session
    variables. If they are missing, borrow them from the compositor.
    """
    env = dict(os.environ)
    if env.get("WAYLAND_DISPLAY") and env.get("DBUS_SESSION_BUS_ADDRESS"):
        return env
    want = {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS",
            "XDG_RUNTIME_DIR", "XAUTHORITY"}
    uid = os.getuid()
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if (proc / "stat").stat().st_uid != uid:
                continue
            if (proc / "comm").read_text().strip() not in (
                "kwin_wayland",
                "plasmashell",
            ):
                continue
            for item in (proc / "environ").read_bytes().split(b"\0"):
                if b"=" in item:
                    key, value = item.split(b"=", 1)
                    name = key.decode(errors="replace")
                    if name in want:
                        env[name] = value.decode(errors="replace")
            break
        except OSError:
            continue
    return env


FRAME_LOCK = threading.Lock()
# A capture can overlap input. Tag it with the revision at capture start
# so a later view never reuses a shot from before a completed action.
_input_revision = object()
_cached_input_revision = _input_revision


def capture_frame() -> Raw:
    with writer() as allowed:
        if not allowed:
            raise ValueError("desktop capture hold is on")
        return _capture_frame_allowed()


def _capture_frame_allowed() -> Raw:
    # Live view: the capture service heartbeats every second and only
    # pushes frames when the screen changes, so freshness is judged by
    # the heartbeat, not the frame file's mtime.
    if LIVE_FRAME_FILE.exists() and LIVE_META_FILE.exists():
        try:
            meta = json.loads(LIVE_META_FILE.read_text())
            if (time.time() - meta.get("ts", 0) < 3.0
                    and meta.get("state", "live") == "live"):
                return Raw("image/jpeg", LIVE_FRAME_FILE.read_bytes(),
                           {"X-Frame-Source": "live"})
        except (OSError, ValueError):
            pass
    return Raw("image/png", _capture_spectacle_frame_allowed(),
               {"X-Frame-Source": "spectacle"})


def _capture_spectacle_frame() -> bytes:
    with writer() as allowed:
        if not allowed:
            raise ValueError("desktop capture hold is on")
        return _capture_spectacle_frame_allowed()


def _capture_spectacle_frame_allowed() -> bytes:
    global _cached_input_revision
    with FRAME_LOCK:
        revision = _input_revision
        fresh = (
            _cached_input_revision is revision
            and FRAME_FILE.exists()
            and time.time() - FRAME_FILE.stat().st_mtime < 1.0
        )
        if fresh:
            return FRAME_FILE.read_bytes()
        env = session_env()
        last_err = ""
        # The response reads the file. Requesting a clipboard copy adds
        # latency on KDE. Retry in a separate Spectacle instance on failure.
        for flags in (["-b", "-n"], ["-b", "-n", "-i"]):
            proc = subprocess.run(
                ["spectacle", *flags, "-o", str(FRAME_FILE)],
                env=env, capture_output=True, timeout=25,
                text=True, errors="replace",
            )
            if proc.returncode == 0 and FRAME_FILE.exists():
                frame = FRAME_FILE.read_bytes()
                _cached_input_revision = revision
                return frame
            last_err = proc.stderr
        raise ValueError(f"frame capture failed: {last_err[:200]}")


CLICK_CODES = {"left": "0xC0", "right": "0xC1", "middle": "0xC2"}


def input_command(action: dict, fast: bool = False) -> list:
    kind = action.get("do")
    if kind == "move":
        return ["ydotool", "mousemove", "--absolute",
                "-x", str(int(action["x"])), "-y", str(int(action["y"]))]
    if kind == "move_rel":
        return ["ydotool", "mousemove",
                "-x", str(int(action["dx"])), "-y", str(int(action["dy"]))]
    if kind == "click":
        return ["ydotool", "click", *(["-D", "4"] if fast else []),
                CLICK_CODES.get(action.get("button", "left"), "0xC0")]
    if kind == "key":
        keys = action["keys"]
        tokens = keys.split() if isinstance(keys, str) else [str(t) for t in keys]
        return ["ydotool", "key", *(["-d", "4"] if fast else []), *tokens]
    if kind == "type":
        if action.get("literal") is True:
            text = action["text"]
            if not isinstance(text, str) or any(
                    not (" " <= c <= "~" or c in "\n\t") for c in text):
                raise ValueError("literal text requires printable ASCII, tabs or newlines")
            return ["ydotool", "type", "--escape=0", "--file=-"]
        return ["ydotool", "type", "--", str(action["text"])]
    raise ValueError(f"unknown input action: {kind}")


def input_audit_detail(spec, length: int) -> str:
    actions = spec.get("actions") if isinstance(spec, dict) else None
    kinds = set()
    if isinstance(actions, list):
        for action in actions:
            kind = action.get("do") if isinstance(action, dict) else None
            if kind in ("move", "move_rel", "click", "key", "type"):
                kinds.add(kind)
            else:
                kinds.add("unknown")
    return f"{','.join(sorted(kinds)) or 'unknown'} length={length}"


def run_input(spec: dict) -> dict:
    global _input_revision
    # Validate the whole batch before any action can have side effects.
    # A dict iterates as strings and used to escape dispatch's handlers as
    # AttributeError, closing the HTTP connection without a response.
    if not isinstance(spec, dict):
        raise ValueError("input body must be an object")
    actions = spec.get("actions", [])
    if not isinstance(actions, list) or any(
            not isinstance(action, dict) for action in actions):
        raise ValueError("actions must be an array of action objects")
    fast = spec.get("fast", False)
    if type(fast) is not bool:
        raise ValueError("fast must be true or false")
    commands = [input_command(action, fast) for action in actions]
    env = session_env()
    results = []
    for action, cmd in zip(actions, commands):
        typed = action["text"] if action.get("do") == "type" and action.get("literal") is True else None
        try:
            proc = subprocess.run(
                cmd, env=env, input=typed, capture_output=True, timeout=15,
                text=True, errors="replace",
            )
        finally:
            # A timeout can still follow a partially delivered action.
            _input_revision = object()
        results.append({"do": action.get("do"), "rc": proc.returncode,
                        "stderr": proc.stderr[-200:]})
    return {"results": results}


def run_drive(spec: dict) -> dict:
    script = Path(__file__).resolve().parent / "drive.py"
    if not script.exists():
        return {"ok": False,
                "error": "drive runner not installed on this node"}
    spec_file = HOME_DIR / f"drive-{uuid.uuid4().hex[:8]}.json"
    spec_file.write_text(json.dumps(spec))
    timeout = max(10, min(int(spec.get("timeout_s", 180)), 600))
    env = session_env()
    try:
        proc = subprocess.run(
            [sys.executable, str(script), str(spec_file)],
            env=env, capture_output=True, timeout=timeout,
            text=True, errors="replace",
        )
    except subprocess.TimeoutExpired:
        return {"ok": False,
                "error": f"drive job timed out after {timeout}s"}
    finally:
        spec_file.unlink(missing_ok=True)
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    if lines:
        try:
            return json.loads(lines[-1])
        except ValueError:
            pass
    return {"ok": False, "error": (proc.stderr or "drive failed")[-400:]}


# ---------------------------------------------------------------- misc


def run_command(spec: dict, agent: str = "") -> dict:
    argv = spec.get("argv")
    if argv:
        cmd = [str(a) for a in argv]
    else:
        cmd = ["/bin/bash", "-c", str(spec.get("cmd", ""))]
    timeout = min(int(spec.get("timeout", 120)), MAX_RUN_SECONDS)
    cwd = str(expand(spec["cwd"])) if spec.get("cwd") else str(Path.home())
    # The command learns which agent asked (the name, never the token),
    # so `house` can record who ran a job that arrived through the node.
    env = dict(os.environ)
    if agent:
        env["HOUSENODE_AGENT"] = agent
    proc = subprocess.run(
        cmd, cwd=cwd, capture_output=True, timeout=timeout, text=True,
        errors="replace", env=env,
    )
    cap = 200_000
    return {
        "rc": proc.returncode,
        "stdout": proc.stdout[-cap:],
        "stderr": proc.stderr[-cap:],
    }


def service_action(spec: dict) -> dict:
    action = str(spec["action"])
    if action not in SERVICE_ACTIONS:
        raise ValueError(f"action not allowed: {action}")
    unit = str(spec["unit"])
    if spec.get("scope") == "system":
        cmd = ["sudo", "-n", "systemctl", action, unit]
    else:
        cmd = ["systemctl", "--user", action, unit]
    proc = subprocess.run(cmd, capture_output=True, timeout=60, text=True,
                          errors="replace")
    return {"rc": proc.returncode, "stdout": proc.stdout[-20_000:],
            "stderr": proc.stderr[-5_000:]}


def quarantine(spec: dict) -> dict:
    path = expand(spec["path"])
    ensure_state_dir(HOME_DIR)
    QUARANTINE_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = QUARANTINE_DIR / f"{stamp}-{path.name}"
    counter = 1
    while target.exists():
        target = QUARANTINE_DIR / f"{stamp}-{counter}-{path.name}"
        counter += 1
    shutil.move(str(path), str(target))
    return {"quarantined": str(target)}


def node_info() -> dict:
    uptime_seconds = 0.0
    try:
        uptime_seconds = float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        pass
    disk = shutil.disk_usage(str(Path.home()))
    addresses = ""
    try:
        addresses = subprocess.run(
            ["hostname", "-I"], capture_output=True, timeout=10, text=True
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    info = {
        "node": NODE_NAME,
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "version": VERSION,
        "uptime_seconds": int(uptime_seconds),
        "disk_free_gb": round(disk.free / 1_000_000_000, 1),
        "addresses": addresses,
    }
    if LIVE_META_FILE.exists():
        try:
            meta = json.loads(LIVE_META_FILE.read_text())
            now = time.time()
            info["liveview"] = {
                **meta,
                "heartbeat_age_ms": int((now - meta.get("ts", 0)) * 1000),
                "frame_age_ms": int(
                    (now - meta.get("last_frame_ts", 0)) * 1000),
            }
        except (OSError, ValueError):
            pass
    return info


# ---------------------------------------------------------------- http


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # keep the journal clean
        pass

    def send_body(self, code: int, content_type: str, body: bytes,
                  headers=None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code: int, payload: dict) -> None:
        self.send_body(code, "application/json", json.dumps(payload).encode())

    def agent_name(self) -> str:
        token = self.headers.get("X-House-Token", "")
        return TOKENS.get(token, "")

    def body_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw or b"{}")

    def dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if method == "GET" and path == "/health":
            self.send_json(200, {"ok": True, "node": NODE_NAME,
                                 "version": VERSION, "capture_contract": CAPTURE_CONTRACT,
                                 "capture_hold": capture_status()})
            return
        agent = self.agent_name()
        if not agent:
            self.send_json(401, {"error": "missing or bad token"})
            return
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        try:
            result = self.route(method, path, query, agent)
            if isinstance(result, Raw):
                self.send_body(200, result.content_type, result.data,
                               result.headers)
            else:
                self.send_json(200, result)
        except FileNotFoundError as exc:
            self.send_json(404, {"error": f"not found: {exc.filename or exc}"})
        except (ValueError, KeyError) as exc:
            self.send_json(400, {"error": f"bad request: {exc}"})
        except subprocess.TimeoutExpired:
            self.send_json(504, {"error": "command timed out"})
        except OSError as exc:
            self.send_json(500, {"error": f"os error: {exc.strerror or exc}"})

    def route(self, method: str, path: str, query: dict, agent: str):
        if method == "GET" and path == "/info":
            return node_info()
        if method == "GET" and path == "/view/frame":
            audit(agent, "view-frame", NODE_NAME)
            return capture_frame()
        if method == "POST" and path == "/input":
            spec = self.body_json()
            length = int(self.headers.get("Content-Length", "0"))
            audit(agent, "input", input_audit_detail(spec, length))
            return run_input(spec)
        if method == "POST" and path == "/drive":
            spec = self.body_json()
            audit(agent, "drive", f"{len(spec.get('steps', []))} steps")
            return run_drive(spec)
        if method == "POST" and path == "/run":
            spec = self.body_json()
            audit(agent, "run", str(spec.get("cmd") or spec.get("argv"))[:200])
            return run_command(spec, agent)
        if method == "POST" and path == "/jobs":
            spec = self.body_json()
            status = start_job(spec)
            audit(agent, "job-start", f"{status['id']}: {status['cmd']}")
            return status
        if method == "GET" and path == "/jobs":
            listing = []
            for entry in sorted(JOBS_DIR.iterdir()):
                if (entry / "status.json").exists():
                    listing.append(reconcile_job(entry.name))
            return {"jobs": listing}
        if method == "GET" and path.startswith("/jobs/"):
            job_id = path.split("/")[2]
            status = reconcile_job(job_id)
            tail = int(query.get("tail", "4000"))
            for name in ("stdout", "stderr"):
                log_file = job_dir(job_id) / f"{name}.log"
                status[name] = (
                    log_file.read_bytes()[-tail:].decode(errors="replace")
                    if log_file.exists() else ""
                )
            return status
        if method == "GET" and path == "/file/read":
            offset = int(query.get("offset", "0"))
            length = int(query.get("length", str(MAX_CHUNK)))
            if query.get("raw") == "1":
                return read_chunk_raw(query["path"], offset, length)
            return read_chunk(query["path"], offset, length)
        if method == "POST" and path == "/file/write":
            spec = self.body_json()
            audit(agent, "file-write", str(spec.get("path")))
            return write_chunk(spec)
        if method == "POST" and path == "/file/fetch":
            spec = self.body_json()
            audit(agent, "file-fetch", f"{spec.get('path')} -> {spec.get('dest')}")
            return fetch_from_peer(spec)
        if method == "POST" and path == "/file/delete":
            spec = self.body_json()
            audit(agent, "file-delete", str(spec.get("path")))
            return quarantine(spec)
        if method == "POST" and path == "/service":
            spec = self.body_json()
            audit(agent, "service",
                  f"{spec.get('action')} {spec.get('unit')} ({spec.get('scope')})")
            return service_action(spec)
        raise ValueError(f"no route: {method} {path}")

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")


class DualStackServer(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except (OSError, AttributeError):
            pass
        super().server_bind()


def main() -> int:
    global TOKENS
    ensure_state_dir(HOME_DIR)
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        TOKENS = load_tokens()
    except (OSError, ValueError) as exc:
        print(f"housenode: cannot load tokens from {AGENTS_FILE}: {exc}",
              file=sys.stderr)
        return 2
    try:
        DualStackServer.address_family = socket.AF_INET6
        server = DualStackServer(("::", PORT), Handler)
    except OSError:
        DualStackServer.address_family = socket.AF_INET
        server = DualStackServer(("0.0.0.0", PORT), Handler)
    print(f"housenode {VERSION} on {NODE_NAME} port {PORT}", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
