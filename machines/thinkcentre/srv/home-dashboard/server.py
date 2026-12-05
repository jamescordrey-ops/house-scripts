#!/usr/bin/env python3
"""Home dashboard + backup-agent start button.

Serves index.html and small endpoints:
  GET  /agent/status -> {"active": bool}
  POST /agent/start  -> runs agent-start.sh as altagent, waits for the
                        dsh sign-in link, returns {"url": ...}
  POST /agent/stop   -> runs agent-stop.sh as altagent
  GET  /watcher/status -> v2 watcher progress
  POST /watcher/stop   -> cancel the v2 watcher
  POST /watcher/toggle -> compatibility alias for stop
  GET  /conveyor/status -> grade dispatch switch status
  POST /conveyor/on     -> turn grade dispatch on
  POST /conveyor/off    -> turn grade dispatch off

Stdlib only. Bound by systemd to the ThinkCentre's tailnet address so
it is reachable on the tailnet and nowhere else. No password by
James's call (2026-11-07): the tailnet is the lock.
"""
import json
import os
import stat
import re
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
INDEX = HERE / "index.html"
CREDITS = HERE / "credits.json"
BELT_STATE = Path("/srv/archive/windmill-stack/pilot/conveyor/belt-state.json")
BELT_MAX_BYTES = 2 * 1024 * 1024


def belt_snapshot():
    try:
        fd = os.open(BELT_STATE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ValueError("not a regular file")
            raw = source.read(BELT_MAX_BYTES + 1)
        if len(raw) > BELT_MAX_BYTES:
            raise ValueError("belt snapshot too large")
        snapshot = json.loads(raw)
        if not isinstance(snapshot, dict):
            raise ValueError("belt snapshot must be an object")
        fields = {
            "seats": ("seat", "family", "machine", "state", "package_id"),
            "waiting": ("package_id", "step", "enqueued_at", "wait_seconds", "alert"),
            "packages": ("package_id", "step", "step_state", "seat", "enqueued_at", "wait_seconds", "alert"),
            "repairs": ("ts", "package_id", "step", "rule", "detail"),
        }
        data = {"generated_at": snapshot.get("generated_at")}
        for key, keys in fields.items():
            rows = snapshot.get(key, [])
            if not isinstance(rows, list):
                raise ValueError("belt section must be a list")
            data[key] = [
                {k: row[k] for k in keys if k in row and type(row[k]) in (str, int, float, bool, type(None))}
                for row in rows if isinstance(row, dict)
            ]
        for source_row, output_row in zip(
            (row for row in snapshot.get("packages", []) if isinstance(row, dict)),
            data["packages"],
        ):
            steps = source_row.get("steps")
            if isinstance(steps, dict):
                output_row["steps"] = {
                    k: v for k, v in steps.items()
                    if k in ("intake", "brief", "briefing", "stage", "staging", "build", "grade", "redo", "settle")
                    and isinstance(v, str) and len(v) <= 64
                }
        terminal = {"accepted", "cancelled", "failed", "done", "rejected", "complete", "completed", "settled"}
        dropped_ids = {
            row.get("package_id") for row in data["packages"]
            if row.get("step_state") in terminal and row.get("package_id") is not None
        }
        data["packages"] = [row for row in data["packages"] if row.get("step_state") not in terminal]
        data["waiting"] = [row for row in data["waiting"] if row.get("package_id") not in dropped_ids]
        for seat in data["seats"]:
            if seat.get("package_id") in dropped_ids:
                seat["package_id"] = None
        return json.dumps(data, allow_nan=False).encode(), 200
    except FileNotFoundError:
        return b'{"status":"missing"}', 200
    except (OSError, ValueError, RecursionError):
        return b'{"status":"unavailable"}', 503
RUN_AS = ["sudo", "-n", "-u", "altagent", "bash", "-lc"]
TOKEN_RE = re.compile(r"https://\S+/\?token=\S+")


def run_as_altagent(cmd: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(RUN_AS + [cmd], capture_output=True, text=True,
                          timeout=timeout)


def agent_active() -> bool:
    p = run_as_altagent(
        'export XDG_RUNTIME_DIR=/run/user/$(id -u); '
        'systemctl --user is-active backup-agent.service', timeout=20)
    return p.stdout.strip() == "active"


V2_RUNNER = "/srv/archive/shield-agent/release-v2/shield_agent.py"
V2_ACTIVE = {"preparing", "loaded", "holding-metadata", "watching-final",
             "buffering", "buffered-playing", "stopping"}


def watcher_v2(action):
    try:
        p = subprocess.run(["/usr/sbin/runuser", "-u", "server", "--",
                            V2_RUNNER, action], capture_output=True,
                           text=True, timeout=45)
        d = json.loads(p.stdout)
        if p.returncode or not isinstance(d, dict) or not isinstance(d.get("phase"), str):
            raise ValueError
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"active": None, "item": None, "total": None, "phase": "error"}
    return {"active": d["phase"] in V2_ACTIVE, "item": d.get("loaded"),
            "total": d.get("total"), "phase": d["phase"]}


def watcher_status():
    return watcher_v2("status")


def watcher_stop():
    return watcher_v2("stop")


def watcher_toggle():
    # Old cached dashboard pages can still stop, but cannot start the old unit.
    return watcher_stop()


CONVEYOR_DISPATCH = "/srv/archive/windmill-stack/pilot/conveyor/source/conveyor/triggers_dispatch.py"


def conveyor_switch(action):
    try:
        p = subprocess.run(["/usr/sbin/runuser", "-u", "server", "--", "python3",
                            CONVEYOR_DISPATCH, "dispatch-switch", action],
                           capture_output=True, text=True, timeout=45)
        d = json.loads(p.stdout)
        if p.returncode or not isinstance(d, dict) or type(d.get("on")) is not bool:
            raise ValueError
        mode = "live" if d["on"] else "off"
        if d.get("mode") != mode:
            raise ValueError
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"on": None, "mode": "error"}
    return {"on": d["on"], "mode": mode}


def latest_signin_url() -> str | None:
    p = run_as_altagent(
        'export XDG_RUNTIME_DIR=/run/user/$(id -u); '
        'journalctl --user -u backup-agent.service -n 1500 --no-pager',
        timeout=20)
    urls = TOKEN_RE.findall(p.stdout)
    return urls[-1] if urls else None


def credits_html() -> str:
    try:
        data = json.loads(CREDITS.read_text())
        orr = data.get("openrouter")
        if not orr:
            return ""
        from datetime import datetime
        from zoneinfo import ZoneInfo
        when = datetime.fromisoformat(data["updated_at"]).astimezone(
            ZoneInfo("America/Indiana/Indianapolis"))
        return ('<p class="note">OpenRouter credits: <strong>$%.2f left</strong> '
                'of $%.0f total. Updated %s.</p>'
                % (orr["left"], orr["total_credits"],
                   when.strftime("%b %d, %I:%M %p")))
    except Exception:
        return ""


def balances_html() -> str:
    try:
        data = json.loads((HERE / "balances.json").read_text())
        from datetime import datetime
        when = datetime.fromisoformat(data["updated_at"])
        rows = "".join(
            '<div>%s: %s</div>' % (svc["name"], svc["line"])
            for svc in data["services"])
        return ('<div style="margin-top:8px;font-size:14px;color:#9fb4c8;line-height:1.55">'
                '%s</div>' % rows)
    except Exception:
        return ""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep the journal quiet
        pass

    def _cors(self):
        origin = self.headers.get("Origin")
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            html = INDEX.read_text(encoding="utf-8").replace("<!--BALANCES-->", balances_html())
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/agent/status":
            self._json({"active": agent_active()})
        elif self.path == "/watcher/status":
            self._json(watcher_status())
        elif self.path == "/conveyor/status":
            self._json(conveyor_switch("status"))
        elif self.path == "/belt/status":
            body, code = belt_snapshot()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/agent/enter":
            import http.client
            import time
            # dsh can answer the token exchange slowly when the box is
            # busy (seen 2026-11-07: a single 10s attempt timed out and
            # the endpoint fell straight through to the 503 page).
            # Retry a few times first; the tap just loads a bit slower.
            cookie = None
            for _attempt in range(4):
                url = latest_signin_url()
                if url and "token=" in url:
                    tok = url.split("token=", 1)[1].split("&")[0]
                    try:
                        import ssl
                        ctx = ssl._create_unverified_context()
                        conn = http.client.HTTPSConnection("thinkcentre.tail30562a.ts.net", 443, timeout=15, context=ctx)
                        conn.request("GET", "/?token=" + tok)
                        resp = conn.getresponse()
                        resp.read()
                        raw = resp.getheader("Set-Cookie") or ""
                        conn.close()
                        if raw:
                            cookie = raw.split(";")[0].strip()
                    except Exception:
                        cookie = None
                if cookie:
                    break
                time.sleep(2)
            if cookie:
                self.send_response(302)
                self.send_header("Location", "https://thinkcentre.tail30562a.ts.net/")
                self.send_header("Set-Cookie", cookie + "; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=86400")
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                body = b"Backup agent link not ready yet. Give it a few seconds and try again."
                self.send_response(503)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        elif self.path == "/agent/open":
            url = "https://thinkcentre.tail30562a.ts.net/open"
            if url:
                self.send_response(302)
                self.send_header("Location", url)
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                body = b"Backup agent link not found yet. Give it a few seconds and try again."
                self.send_response(503)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path == "/agent/start":
            run_as_altagent("/home/altagent/bin/agent-start.sh 4",
                            timeout=120)
            self._json({"url": latest_signin_url()})
        elif self.path == "/agent/stop":
            run_as_altagent("/home/altagent/bin/agent-stop.sh", timeout=60)
            self._json({"active": agent_active()})
        elif self.path == "/watcher/stop":
            self._json(watcher_stop())
        elif self.path == "/watcher/toggle":
            self._json(watcher_toggle())
        elif self.path in ("/conveyor/on", "/conveyor/off"):
            self._json(conveyor_switch(self.path.rsplit("/", 1)[1]))
        else:
            self.send_error(404)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        req = self.headers.get("Access-Control-Request-Headers")
        if req:
            self.send_header("Access-Control-Allow-Headers", req)
        self.send_header("Content-Length", "0")
        self.end_headers()


if __name__ == "__main__":
    import sys
    addr = sys.argv[1] if len(sys.argv) > 1 else "100.64.0.1"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8890
    ThreadingHTTPServer((addr, port), Handler).serve_forever()
