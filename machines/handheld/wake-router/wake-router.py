#!/usr/bin/env python3
"""Route local doorbell rings using only the Python standard library."""

import argparse
import fnmatch
import fcntl
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

RETENTION = 7 * 24 * 60 * 60
RING = re.compile(r"^(\d+(?:\.\d+)?) ([0-2]\d:[0-5]\d:[0-5]\d) RING (\S+) file (.+)$")
FIELDS = {"chief-continue": ("chief", "stream_dir"),
          "start-unit": ("unit",), "notify": ()}


def load_routes(path):
    routes = json.loads(path.read_text())
    if not isinstance(routes, list):
        raise ValueError("routes must be a JSON list")
    ids = set()
    for route in routes:
        if not isinstance(route, dict) or route.get("action") not in FIELDS:
            raise ValueError("each route needs a supported action")
        for field in ("id", "match_glob", *FIELDS[route["action"]]):
            if not isinstance(route.get(field), str) or not route[field]:
                raise ValueError(f"route needs a nonempty string: {field}")
        if route["id"] in ids:
            raise ValueError("route ids must be unique")
        ids.add(route["id"])
    return routes


def save_state(path, data):
    fd, name = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(data, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def log_event(directory, **fields):
    with (directory / "wake-log.jsonl").open("a") as handle:
        handle.write(json.dumps({"time": time.time(), **fields}) + "\n")


def notify(directory, line, route_id):
    with (directory / "NOTIFY.log").open("a") as handle:
        handle.write(f"{route_id}\t{line}\n")

def continuation_marker(route):
    return f"wake-router:continuation route={route['id']}"


def is_continuation_ring(route, status_path):
    """True when the finished job ran a brief this router generated
    for the route: the marker written into next-brief.md is carried
    into the job folder's brief.txt by the driver."""
    try:
        brief = Path(status_path).parent / "brief.txt"
        return continuation_marker(route) in brief.read_text(errors="replace")
    except OSError:
        return False


def fire(route, path, line, key, directory):
    action = route["action"]
    command = None
    error = None
    try:
        if action == "chief-continue":
            stream = Path(route["stream_dir"]).expanduser().absolute()
            template = stream / "continue.md"
            if (stream / "stream-complete.txt").exists():
                # A completed stream never dispatches again. Without
                # this check the route self-loops: every dispatched
                # chief's own finish rings the route and launches
                # another chief, saturating chief concurrency.
                log_event(directory, route_id=route["id"], ring_key=key,
                          ring=line, action="chief-continue",
                          requested_action=route["action"],
                          exit_status=None, error=None,
                          skipped="stream_complete")
                return
            if is_continuation_ring(route, path):
                # A chief finish does not drive the stream; the
                # worker finishes do. Skipping the finishes of chiefs
                # this router dispatched breaks the guard-chief chain
                # even before the stream completes.
                log_event(directory, route_id=route["id"], ring_key=key,
                          ring=line, action="chief-continue",
                          requested_action=route["action"],
                          exit_status=None, error=None,
                          skipped="continuation_ring")
                return
            if template.exists():
                result = stream / "last-result.txt"
                result.write_bytes(Path(path).read_bytes())
                brief = stream / "next-brief.md"
                replacements = {"FINISHED_JOB": path, "RESULT_PATH": str(result)}
                brief.write_text(re.sub(r"\{\{(FINISHED_JOB|RESULT_PATH)\}\}",
                                        lambda m: replacements[m[1]],
                                        template.read_text())
                                 + f"\n<!-- {continuation_marker(route)} -->\n")
                launcher = os.environ.get(
                    "WAKE_ROUTER_CHIEF_LAUNCHER",
                    os.path.expanduser("~/house-scripts/scripts/chief-launch.sh"))
                command = [launcher, "--chief", route["chief"], "--brief",
                           str(brief), "--dir", str(stream)]
            else:
                action = "notify"
        elif action == "start-unit":
            command = ["systemctl", "--user", "start", route["unit"]]
        if action == "notify":
            notify(directory, line, route["id"])
            status = 0
        else:
            # Avoid copying command output, which may contain secrets, into logs.
            status = subprocess.run(command, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, check=False).returncode
    except OSError as exc:
        status = 127 if isinstance(exc, FileNotFoundError) else 1
        error = f"{type(exc).__name__}: errno={exc.errno}"
    except UnicodeError:
        status = 1
        error = "invalid text encoding"
    log_event(directory, route_id=route["id"], ring_key=key, ring=line,
              action=action, requested_action=route["action"],
              exit_status=status, error=error)


def expired_history(directory):
    """Keep expiry logging once-only even after epoch-based state pruning."""
    keys = set()
    path = directory / "wake-log.jsonl"
    if path.exists():
        with path.open() as handle:
            for line in handle:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict) or event.get("event") != "expired":
                    continue
                key = event.get("ring_key")
                if (isinstance(key, list) and len(key) == 2
                        and all(isinstance(part, str) for part in key)):
                    keys.add(json.dumps(key))
    return keys


def process(line, routes, state, data, logged_expired):
    line = line.rstrip("\r\n")
    fields = line.split(None, 3)
    if len(fields) < 3 or fields[2] != "RING":
        return
    match = RING.fullmatch(line)
    if match is None or int(match[2][:2]) > 23:
        log_event(state.parent, event="malformed", ring=line,
                  route_id=None, ring_key=None, action=None, exit_status=None)
        return
    epoch, _, _, path = match.groups()
    key = [path, epoch]
    encoded = json.dumps(key)
    if encoded in data["seen"]:
        return
    if float(epoch) < max(time.time() - RETENTION, data["created_at"]):
        if encoded not in logged_expired:
            log_event(state.parent, event="expired", ring=line, ring_key=key,
                      route_id=None, action="expired", exit_status=None)
            logged_expired.add(encoded)
            data["expired"][encoded] = float(epoch)
            save_state(state, data)
        return
    # Claim before dispatch: a crash may lose an action, but cannot retry it.
    data["seen"][encoded] = time.time()
    save_state(state, data)
    matched = [r for r in routes
               if fnmatch.fnmatchcase(path, os.path.expanduser(r["match_glob"]))]
    if not matched:
        log_event(state.parent, event="unmatched", ring=line, ring_key=key,
                  route_id=None, action=None, exit_status=None)
    for route in matched:
        fire(route, path, line, key, state.parent)


def run(args):
    routes = load_routes(args.routes)
    state = args.state.absolute()
    state.parent.mkdir(parents=True, exist_ok=True)
    with Path(str(state) + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        now = time.time()
        data = json.loads(state.read_text()) if state.exists() else {"seen": {}}
        if not isinstance(data, dict):
            raise ValueError("invalid state: expected a JSON object")
        # Upgrade existing state conservatively: prior backlog cannot dispatch.
        data.setdefault("created_at", now)
        data.setdefault("expired", {})
        if (not isinstance(data["created_at"], (int, float)) or
                not math.isfinite(data["created_at"])):
            raise ValueError("invalid state: created_at must be a finite time")
        for field in ("seen", "expired"):
            marks = data[field]
            if not isinstance(marks, dict) or any(
                    not isinstance(v, (int, float)) or not math.isfinite(v)
                    for v in marks.values()):
                raise ValueError(f"invalid state: {field} must map ring keys to times")
            data[field] = {k: v for k, v in marks.items() if v >= now - RETENTION}
        save_state(state, data)
        logged_expired = expired_history(state.parent) | set(data["expired"])
        rings = args.ring_log.open(encoding="utf-8", errors="replace")
        try:
            while True:
                position = rings.tell()
                line = rings.readline()
                if line and line.endswith("\n"):
                    process(line, routes, state, data, logged_expired)
                    continue
                if args.once:
                    return
                rings.seek(position)
                time.sleep(0.25)
                try:
                    current = args.ring_log.stat()
                except FileNotFoundError:
                    continue
                opened = os.fstat(rings.fileno())
                if (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
                    replacement = args.ring_log.open(encoding="utf-8", errors="replace")
                    rings.close()
                    rings = replacement
                elif current.st_size < position:
                    rings.seek(0)
        finally:
            rings.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ring-log", required=True, type=Path)
    parser.add_argument("--routes", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    try:
        run(args)
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"wake-router: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
