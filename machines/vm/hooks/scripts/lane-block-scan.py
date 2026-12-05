#!/usr/bin/env python3
"""Build-block scanner for the lane-watcher-dispatch hook.

Why this exists (2026-11-22): the lane watcher observes every build
finish and records it in state.json under grade_dispatch / fix_dispatch,
but it only emits a judgment outbox batch for events it classifies as
needing Five's judgment. A build that ends BLOCKED produces no batch:
the finish lands in grade_dispatch and typically rests as a
malformed-follow-on hold, which only the hourly lane sweep surfaces.
Round nightly-reconcile-2-50 blocked at ~01:05 and Five learned of it
at the 01:28 sweep.

This scanner closes that hole. On each hook poll it looks for build
finishes the watcher has newly recorded, reads the finished job's own
result.txt (first line BLOCKED is the seat driver's block verdict),
and prints one line:

  WAKE <json>   at least one newly observed build blocked
  SILENT        no new blocks (or nothing new to check)

Each finish identity is checked exactly once; the dedupe set lives at
~/hooks/state/lane-watcher-dispatch.blocks.json. On the first ever run
the dedupe is seeded with every finish already in watcher state, so
history never floods the wake path. Finishes older than two hours are
marked seen without a remote read (a block that old is the sweep's
story, not a fresh wake). A job whose result cannot be read is left
unchecked and retried on later polls until it ages past the window.

Fixture mode (BLOCK_SCAN_LOCAL_ROOT=<dir>): watcher state is read from
<dir>/state.json, the dedupe from <dir>/dedupe.json, and job files from
<dir>/jobs/<job path>. Used to prove the decision logic on a fabricated
blocked entry via hooks.dry_run without touching real watcher state.

DRY=1 suppresses dedupe writes outside fixture mode.
"""
import json
import os
import shlex
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
FRESH_WINDOW_SECS = 2 * 3600
MAX_READS_PER_RUN = 8
SSH_TARGETS = {
    "handheld-ts": "bazzite@handheld-ts",
    "pclinux-ts": "bazzite@pclinux-ts",
    "thinkcentre-ts": "server@thinkcentre-ts",
}


def load_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def candidates(state):
    out = []
    for section in ("grade_dispatch", "fix_dispatch"):
        entries = state.get(section)
        if not isinstance(entries, dict):
            continue
        for key, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            event = entry.get("event")
            if not isinstance(event, dict):
                continue
            if event.get("kind") != "build-finish":
                continue
            path = event.get("path") or ""
            if not path.endswith("/status.txt"):
                continue
            identity = entry.get("identity") or key
            out.append({
                "key": "%s:%s" % (section, identity),
                "job_dir": path[: -len("/status.txt")],
                "source": event.get("source") or "",
                "version": event.get("version") or 0,
            })
    return out


def read_job_local(root, job_dir):
    base = os.path.join(root, "jobs", job_dir.lstrip("/"))
    first = ""
    stage = ""
    try:
        with open(os.path.join(base, "result.txt")) as f:
            first = f.readline().strip()
    except (OSError, UnicodeError):
        return None
    if not first:
        return None
    try:
        with open(os.path.join(base, "stage-dir.txt")) as f:
            stage = f.readline().strip()
    except (OSError, UnicodeError):
        pass
    return first, stage


def read_job_ssh(alias, job_dir):
    target = SSH_TARGETS.get(alias, alias)
    remote = ("first=$(head -n 1 -- %s 2>/dev/null) || exit 1; "
              "printf '%%s\\n' \"$first\"; head -n 1 -- %s 2>/dev/null || :") % (
        shlex.quote(job_dir + "/result.txt"),
        shlex.quote(job_dir + "/stage-dir.txt"),
    )
    try:
        out = subprocess.run(
            ["ssh", "-F", "/home/hatch/.ssh/config", "-o", "ConnectTimeout=8",
             "-o", "BatchMode=yes", target, remote],
            capture_output=True, text=True, timeout=30)
    except Exception as e:
        print("block-scan: ssh error for %s: %s" % (job_dir, e), file=sys.stderr)
        return None
    if out.returncode != 0:
        print("block-scan: ssh failed for %s (rc=%s)" % (job_dir, out.returncode),
              file=sys.stderr)
        return None
    lines = out.stdout.split('\n', 2)
    first = lines[0].strip()
    if not first:
        return None
    stage = lines[1].strip() if len(lines) > 1 else ""
    return first, stage


def main():
    fixture = os.environ.get("BLOCK_SCAN_LOCAL_ROOT", "")
    dry = os.environ.get("DRY", "0") == "1" and not fixture
    if fixture:
        state_path = os.path.join(fixture, "state.json")
        dedupe_path = os.path.join(fixture, "dedupe.json")
    else:
        state_dir = os.environ.get("LANE_WATCH_STATE",
                                   os.path.join(HOME, ".local/state/lane-watcher"))
        state_path = os.path.join(state_dir, "state.json")
        dedupe_path = os.environ.get(
            "BLOCK_SCAN_DEDUPE",
            os.path.join(HOME, "hooks/state/lane-watcher-dispatch.blocks.json"))

    state = load_json(state_path)
    if not isinstance(state, dict):
        print("SILENT")
        return
    cands = candidates(state)

    dedupe = load_json(dedupe_path)
    seeded = False
    if not isinstance(dedupe, dict) or not isinstance(dedupe.get("checked"), dict):
        dedupe = {"checked": {c["key"]: {"result": "seed", "at": time.time()}
                              for c in cands}}
        seeded = True
    checked = dedupe["checked"]

    now = time.time()
    blocks = []
    reads = 0
    changed = seeded
    for cand in cands:
        if cand["key"] in checked:
            continue
        version_secs = cand["version"] / 1e9 if cand["version"] else 0
        if not version_secs or now - version_secs > FRESH_WINDOW_SECS:
            checked[cand["key"]] = {"result": "stale", "at": now}
            changed = True
            continue
        if reads >= MAX_READS_PER_RUN:
            continue
        reads += 1
        alias = cand["source"].split("/")[0] if cand["source"] else ""
        if fixture:
            got = read_job_local(fixture, cand["job_dir"])
        else:
            got = read_job_ssh(alias, cand["job_dir"])
        if got is None:
            # Inconclusive: leave unchecked, retry on a later poll until
            # the finish ages out of the fresh window.
            continue
        first, stage = got
        checked[cand["key"]] = {"result": first or "empty", "at": now}
        changed = True
        if first == "BLOCKED":
            package = os.path.basename(stage.rstrip("/")) if stage else None
            blocks.append({
                "package": package,
                "job_id": os.path.basename(cand["job_dir"]),
                "job_dir": cand["job_dir"],
                "host": alias,
                "stage_dir": stage or None,
            })

    if changed and not dry:
        save_json(dedupe_path, dedupe)

    if blocks:
        print("WAKE " + json.dumps({"build_blocks": blocks}))
    else:
        print("SILENT")


if __name__ == "__main__":
    main()
