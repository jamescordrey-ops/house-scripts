# shadow_reconcile: composite lane probe for the agent-browser pipeline (shadow mode).
# Runs inside a Windmill worker on the ThinkCentre. SSHes to the handheld and
# the PC with the dedicated windmill-lane key and classifies every Codex seat
# and the Claude lane from COMBINED evidence (status.txt + result artifacts +
# output mtimes + tmux session + driver process), never status.txt alone.
# Observe only: it launches nothing and writes nothing outside its temp dir.
import json
import os
import subprocess
import tempfile
import time

KEY_PATH = "/windmill-keys/windmill-lane"
KNOWN_HOSTS = (
    "100.64.0.1 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGJKNVVg5pwu8ja9G/1Wi0v9dfkuUh1fB3zTt8UJ2q48\n"
    "100.64.0.1 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICcVs7rj/kAquQVtid2NDSvnbImfzUpH5ibWPT2x05uD\n"
)
# Both lane hosts are reached on their Tailscale addresses (Tailscale SSH),
# the route proven to accept the dedicated key from inside the worker
# container. The PC's LAN sshd rejects the container's source under the
# authorized_keys from= restriction; see the build report's rough edges.
TARGETS = [
    {"machine": "handheld", "ssh": "bazzite@100.64.0.1", "hermes": True},
    {"machine": "pc", "ssh": "bazzite@100.64.0.1", "hermes": False},
]
GROWING_AGE_S = 120

COLLECTOR = r'''
import json, os, glob, subprocess, time

HOME = os.path.expanduser("~")

def finfo(path):
    try:
        st = os.stat(path)
        return {"exists": True, "size": st.st_size, "mtime": int(st.st_mtime)}
    except OSError:
        return {"exists": False}

def first_line(path, limit=140):
    try:
        with open(path, "r", errors="replace") as f:
            return f.readline().strip()[:limit]
    except OSError:
        return None

def newest_subdir(base):
    import re
    subs = [d for d in glob.glob(os.path.join(base, "*"))
            if os.path.isdir(d) and re.match(r"^\d{8}-\d{6}-\d+$", os.path.basename(d))]
    if not subs:
        return None
    return max(subs, key=lambda d: os.path.basename(d))

def job_info(base):
    d = newest_subdir(base)
    if not d:
        return None
    files = {}
    for name in ["status.txt", "result.txt", "build-results.md", "findings.md", "transcript.txt", "stderr.txt"]:
        files[name] = finfo(os.path.join(d, name))
    newest_mtime = 0
    newest_file = None
    try:
        for name in os.listdir(d):
            p = os.path.join(d, name)
            if os.path.isfile(p):
                m = os.stat(p).st_mtime
                if m > newest_mtime:
                    newest_mtime = m
                    newest_file = name
    except OSError:
        pass
    sess = None
    sp = os.path.join(d, "tmux-session.txt")
    if os.path.exists(sp):
        sess = first_line(sp, 120)
    return {
        "job_id": os.path.basename(d),
        "dir": d,
        "files": files,
        "status_line": first_line(os.path.join(d, "status.txt")) if files["status.txt"]["exists"] else None,
        "newest_file": newest_file,
        "newest_mtime": int(newest_mtime) if newest_mtime else None,
        "tmux_session": sess,
    }

def run(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return out.stdout
    except Exception:
        return ""

tmux_raw = run(["tmux", "ls"])
tmux_sessions = [l.split(":")[0] for l in tmux_raw.splitlines() if ":" in l]
driver_procs = [l[:220] for l in run(["pgrep", "-a", "-f", "rc-job"]).splitlines() if "pgrep" not in l]
units_raw = run(["systemctl", "--user", "list-units", "--all", "--no-legend", "--no-pager"])
job_units = [l.strip()[:160] for l in units_raw.splitlines() if any(k in l.lower() for k in ("codex", "claude", "job", "agent-browser"))][:20]
rollout_newest = None
count = 0
for root, dirs, fnames in os.walk(os.path.join(HOME, ".codex", "sessions")):
    for fn in fnames:
        if fn.endswith(".jsonl"):
            count += 1
            try:
                m = os.stat(os.path.join(root, fn)).st_mtime
                if rollout_newest is None or m > rollout_newest:
                    rollout_newest = m
            except OSError:
                pass
    if count > 3000:
        break
daemon = bool(run(["pgrep", "-f", "codex app-server"]).strip())

out = {"collected_at": int(time.time()), "codex_seats": {}, "machine": {
    "tmux_sessions": tmux_sessions,
    "driver_processes": driver_procs[:12],
    "job_units": job_units,
    "codex_rollout_newest_mtime": int(rollout_newest) if rollout_newest else None,
    "codex_daemon_running": daemon,
}}
seat_map = {"seat1": "codex-jobs"}
for n in range(2, 8):
    seat_map["seat%d" % n] = "codex-jobs-seat%d" % n
for seat, base in seat_map.items():
    p = os.path.join(HOME, base)
    out["codex_seats"][seat] = job_info(p) if os.path.isdir(p) else None
cj = os.path.join(HOME, "claude-jobs")
out["claude"] = job_info(cj) if os.path.isdir(cj) else None
hermes = None
try:
    import pwd, re
    pwd.getpwnam("hermes")
    tree = run(["loginctl", "user-status", "hermes"])
    units = []
    for line in tree.splitlines():
        m = re.search(r"[\u251c\u2514]\u2500\s*(\S+\.service)", line)
        if m and m.group(1) not in units:
            units.append(m.group(1))
    persistent = {"hermes-webui.service", "hermes-gateway.service", "cecd.service",
                  "dbus-broker.service", "mpris-proxy.service", "gvfs-daemon.service",
                  "at-spi-bus-launcher.service", "at-spi-dbus-bus.service",
                  "steamos-manager.service", "init.scope"}
    job_units = [u for u in units if u not in persistent
                 and not re.match(r"user@\d+\.service$", u)
                 and not u.endswith(".scope")]
    hermes = {"units": units, "job_units": job_units}
except Exception:
    hermes = None
out["hermes"] = hermes
print(json.dumps(out))
'''


def collect(target, kh_path):
    cmd = [
        "ssh", "-i", KEY_PATH,
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=8",
        "-o", "StrictHostKeyChecking=yes",
        "-o", "UserKnownHostsFile=" + kh_path,
        "-o", "LogLevel=ERROR",
        target["ssh"], "python3", "-",
    ]
    proc = subprocess.run(cmd, input=COLLECTOR, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError("ssh/collect failed rc=%d: %s" % (proc.returncode, proc.stderr.strip()[:200]))
    for line in reversed(proc.stdout.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            return json.loads(line)
    raise RuntimeError("collector produced no JSON: %s" % proc.stdout[:200])


def classify(job, machine_ev, seat_hint, now):
    """Return (state, evidence) from combined signals, never status.txt alone."""
    if job is None:
        return "idle", {"reason": "no job folders for this seat"}
    files = job["files"]
    has_status = bool(files.get("status.txt", {}).get("exists"))
    artifact_names = [k for k in ("result.txt", "build-results.md", "findings.md") if files.get(k, {}).get("exists")]
    newest_mtime = job.get("newest_mtime") or 0
    age = int(now - newest_mtime) if newest_mtime else None
    growing = age is not None and age <= GROWING_AGE_S
    sess_alive = bool(job.get("tmux_session")) and job["tmux_session"] in machine_ev.get("tmux_sessions", [])
    driver_alive = False
    for p in machine_ev.get("driver_processes", []):
        if seat_hint and seat_hint in p:
            driver_alive = True
        if job["job_id"] in p or (job.get("dir") and job["dir"] in p):
            driver_alive = True
    # The design's false-FAIL case: the driver wrote status.txt (even FAIL)
    # while the job itself kept producing output afterwards. Activity files
    # written after the status file, and still fresh, mean the job outlived
    # its status line: count it as running, not finished.
    status_mtime = files.get("status.txt", {}).get("mtime") if has_status else None
    activity_mtime = 0
    for k in ("transcript.txt", "result.txt", "build-results.md", "findings.md", "stderr.txt"):
        m = files.get(k, {}).get("mtime")
        if m and m > activity_mtime:
            activity_mtime = m
    post_status_growth = bool(
        has_status and status_mtime and activity_mtime > status_mtime + 5
        and (now - activity_mtime) <= 300
    )
    ev = {
        "status_txt": has_status,
        "status_line": job.get("status_line"),
        "result_artifacts": artifact_names,
        "newest_file": job.get("newest_file"),
        "newest_output_age_s": age,
        "output_growing": growing,
        "post_status_growth": post_status_growth,
        "tmux_session": job.get("tmux_session"),
        "tmux_alive": sess_alive,
        "driver_process_alive": driver_alive,
    }
    if sess_alive or driver_alive or post_status_growth or (growing and not has_status):
        state = "running"
        if has_status:
            ev["status_disagreement"] = True
    elif has_status:
        state = "finished-unverified"
        if not artifact_names:
            ev["artifact_missing"] = True
    else:
        state = "unknown"
        ev["reason"] = "no status.txt and no activity evidence"
    return state, ev


def probe_all():
    now = int(time.time())
    doc = {"probed_at": now, "probe": "windmill lane_probe v1 (shadow, observe-only)", "lanes": []}
    with tempfile.TemporaryDirectory() as td:
        kh = os.path.join(td, "known_hosts")
        with open(kh, "w") as f:
            f.write(KNOWN_HOSTS)
        for target in TARGETS:
            machine = target["machine"]
            try:
                raw = collect(target, kh)
            except Exception as e:
                for n in range(1, 8):
                    doc["lanes"].append({"machine": machine, "lane": "codex", "seat": n,
                                         "job_id": None, "state": "unknown",
                                         "evidence": {"error": str(e)[:240]}})
                doc["lanes"].append({"machine": machine, "lane": "claude", "seat": None,
                                      "job_id": None, "state": "unknown",
                                      "evidence": {"error": str(e)[:240]}})
                continue
            mev = raw.get("machine", {})
            machine_block = {
                "codex_daemon_running": mev.get("codex_daemon_running"),
                "codex_rollout_newest_mtime": mev.get("codex_rollout_newest_mtime"),
                "tmux_sessions": mev.get("tmux_sessions", []),
                "job_units": mev.get("job_units", []),
            }
            for n in range(1, 8):
                seat_key = "seat%d" % n
                job = raw.get("codex_seats", {}).get(seat_key)
                hint = None if n == 1 else "seat%d" % n
                if n == 1:
                    hint = "codex-rc-job.sh"
                state, ev = classify(job, mev, hint, now)
                ev["machine_evidence"] = machine_block
                doc["lanes"].append({"machine": machine, "lane": "codex", "seat": n,
                                     "job_id": job["job_id"] if job else None,
                                     "state": state, "evidence": ev})
            cjob = raw.get("claude")
            state, ev = classify(cjob, mev, "claude-rc-job", now)
            ev["machine_evidence"] = machine_block
            doc["lanes"].append({"machine": machine, "lane": "claude", "seat": None,
                                 "job_id": cjob["job_id"] if cjob else None,
                                 "state": state, "evidence": ev})
            if target.get("hermes"):
                h = raw.get("hermes") or {}
                job_units = h.get("job_units", [])
                hstate = "running" if job_units else "idle"
                hev = {"job_units": job_units, "all_units_seen": h.get("units", []),
                       "note": "evidence is the hermes user unit tree (loginctl): persistent services (webui, gateway) are excluded; any remaining unit is a transient job unit. Default vs Clean attribution depends on the unit name when a job is running"}
                for profile in ("default", "clean"):
                    doc["lanes"].append({"machine": machine, "lane": "hermes-" + profile,
                                         "seat": None, "job_id": None, "state": hstate,
                                         "evidence": hev})
    doc["lanes"].append({"machine": "thinkcentre", "lane": "dsh", "seat": None, "job_id": None,
                         "state": "unknown",
                         "evidence": {"reachable": False,
                                      "reason": "thinkcentre host sshd is not reachable from the windmill worker (host firewall); dsh is deferred per the design (launch route not recovered)"}})
    return doc



SHADOW_DIR = "/shadow"
HISTORY_MAX_BYTES = 2_000_000


def main():
    doc = probe_all()
    # Keep the sweep's existing shadow path and lane shape. Attach conveyor ownership
    # only to a matching job. The live composite probe remains the lane evidence.
    conveyor_path = "/pilot/conveyor/state-latest.json"
    try:
        conveyor = json.load(open(conveyor_path))
        doc["conveyor"] = {"probed_at": conveyor["probed_at"],
                           "state_file": "/srv/archive/windmill-stack/pilot/conveyor/state-latest.json",
                           "packages": {k: {"state": p.get("state"), "driver": p.get("driver"),
                                             "needs_five": p.get("needs_five", False),
                                             "awaiting_five": p.get("awaiting_five", False)}
                                        for k, p in conveyor.get("packages", {}).items()}}
        owned = {(l["machine"], l["lane"], l["seat"], l["job_id"]): l for l in conveyor["lanes"]}
        for lane in doc["lanes"]:
            match = owned.get((lane["machine"], lane["lane"], lane.get("seat"), lane.get("job_id")))
            if match:
                lane["evidence"]["conveyor"] = {k: match["evidence"].get(k) for k in ("package_id", "driver", "stage")}
    except FileNotFoundError:
        pass
    os.makedirs(SHADOW_DIR, exist_ok=True)
    tmp = os.path.join(SHADOW_DIR, ".state-latest.tmp")
    with open(tmp, "w") as f:
        json.dump(doc, f, indent=1, sort_keys=True)
    os.replace(tmp, os.path.join(SHADOW_DIR, "state-latest.json"))
    lanes_summary = {}
    for l in doc["lanes"]:
        key = l["machine"] + "/" + l["lane"]
        if l.get("seat"):
            key += "/seat%d" % l["seat"]
        lanes_summary[key] = {"job": l.get("job_id"), "state": l["state"]}
    summary = {"ts": doc["probed_at"], "lanes": lanes_summary}
    hist = os.path.join(SHADOW_DIR, "history.jsonl")
    with open(hist, "a") as f:
        f.write(json.dumps(summary) + "\n")
    try:
        if os.path.getsize(hist) > HISTORY_MAX_BYTES:
            lines = open(hist).read().splitlines()
            with open(hist, "w") as f:
                f.write("\n".join(lines[len(lines) // 2:]) + "\n")
    except OSError:
        pass
    return summary
