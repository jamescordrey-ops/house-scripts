# Deploy the shadow conveyor scripts + schedule to Windmill.
# Runs ON the ThinkCentre host: reads the admin password locally, logs in to
# the local API, creates (or versions) the scripts, and creates the schedule.
# The password is never printed or sent anywhere except the local login call.
import json
from pathlib import Path
import sys
import urllib.request

BASE = "http://192.168.1.10:8077/api"
WS = "agent-browser-pipeline"


def call(method, path, token=None, body=None):
    req = urllib.request.Request(BASE + path, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(req, data=data, timeout=60) as resp:
        raw = resp.read().decode()
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def main():
    if "--conveyor" in sys.argv:
        sys.path.insert(0, str(Path(__file__).resolve().parent / "conveyor"))
        import deploy_conveyor
        return deploy_conveyor.main()
    pw = open("/srv/archive/windmill-stack/admin-password.txt").read().strip()
    token = call("POST", "/auth/login", body={"email": "admin@windmill.dev", "password": pw})
    if not isinstance(token, str) or len(token) < 10:
        print("LOGIN FAILED")
        return 1
    print("login OK")

    schema = {"$schema": "https://json-schema.org/draft/2020-12/schema",
              "type": "object", "properties": {}, "required": []}
    for path, fname, summary in [
        ("f/agent_browser_pipeline/lane_probe", str(Path(__file__).resolve().parent / "lane_probe.py"),
         "Composite lane probe (shadow, observe-only): SSH-probes handheld + PC Codex seats and Claude lanes, classifies from combined evidence"),
        ("f/agent_browser_pipeline/shadow_reconcile", str(Path(__file__).resolve().parent / "shadow_reconcile.py"),
         "Shadow reconcile: runs the composite probe and writes /shadow/state-latest.json + history.jsonl on the ThinkCentre. Launches nothing."),
    ]:
        content = open(fname).read()
        body = {"path": path, "summary": summary, "description": summary,
                "content": content, "language": "python3", "schema": schema}
        try:
            cur = call("GET", "/w/%s/scripts/get/p/%s" % (WS, path), token=token)
            body["parent_hash"] = cur["hash"]
            print(path, "exists; creating new version from hash", cur["hash"][:12])
        except Exception:
            print(path, "new script")
        res = call("POST", "/w/%s/scripts/create" % WS, token=token, body=body)
        print(path, "created hash:", str(res)[:80])

    sched_path = "f/agent_browser_pipeline/shadow_reconcile_every_2min"
    try:
        cur = call("GET", "/w/%s/schedules/get/%s" % (WS, sched_path), token=token)
        print("schedule exists:", cur.get("schedule"), "enabled:", cur.get("enabled"))
    except Exception:
        res = call("POST", "/w/%s/schedules/create" % WS, token=token, body={
            "path": sched_path,
            "schedule": "0 */2 * * * *",
            "timezone": "America/Indiana/Indianapolis",
            "script_path": "f/agent_browser_pipeline/shadow_reconcile",
            "is_flow": False,
            "args": {},
            "enabled": True,
            "summary": "Shadow reconcile every 2 minutes (observe only)",
        })
        print("schedule created:", str(res)[:80])
    return 0


if __name__ == "__main__":
    sys.exit(main())
