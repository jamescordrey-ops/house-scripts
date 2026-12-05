#!/usr/bin/env python3
"""Grade-finish scanner for the lane-watcher-dispatch hook.

Why this exists (2026-11-22): the lane watcher observes every grade
finish (its grade_dispatch rows carry wake_ordinary='grade-finish'),
but a finished grade only reached Five through the round coordinator
or the hourly sweep. James asked for a direct wake on grade finishes,
the twin of the build-block wake.

Signal source: a finished grade writes its verdict deliverable,
GRADE-VERDICT.md, into the grade staging dir under the staging root
(/home/bazzite/grades) on the grade host (handheld-ts or pclinux-ts).
The verdict file's mtime is the finish time, its first line is the
verdict word (ACCEPT / NOT ACCEPT), and the follow-on.json staged in
the same dir names the package. The conveyor records were rejected as
the source: in the current external-driver flow they stay in their
registration shape (no finish fields are ever written back), and the
grade job dirs on the seat hosts are deleted soon after the grade
ends, so neither carries a durable finish. The staging dir persists.

This scanner closes the hole. On each hook poll it lists the staging
root once per host (one SSH per host), looks for verdict files it has
not seen, and prints one line:

  WAKE <json>   at least one newly observed grade finish
  SILENT        no new finishes (or nothing new to check)

Each finish identity (host + staging dir + verdict mtime) is checked
exactly once; the dedupe set lives at
~/hooks/state/lane-watcher-dispatch.grades.json. On the first ever
run the dedupe is seeded with every verdict already in the staging
roots, so history never floods the wake path. Verdicts older than
two hours are marked seen without a wake (a finish that old is the
sweep's story, not a fresh wake). A host whose listing fails is
skipped for that run and retried on later polls.

Fixture mode (GRADE_SCAN_LOCAL_ROOT=<dir>): staging roots are read
from <dir>/hosts/<host>/grades/ and the dedupe from
<dir>/dedupe.json. Used to prove the decision logic on a fabricated
verdict via hooks.dry_run without touching real state.

DRY=1 suppresses dedupe writes outside fixture mode.
"""
import json
import os
import re
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
FRESH_WINDOW_SECS = 2 * 3600
DETAIL_WINDOW_SECS = 3 * 3600
MAX_FRESH_PER_RUN = 8
STAGING_ROOT = "/home/bazzite/grades"
VERDICT_NAME = "GRADE-VERDICT.md"
SSH_TARGETS = {
    "handheld-ts": "bazzite@handheld-ts",
    "pclinux-ts": "bazzite@pclinux-ts",
}

REMOTE_LISTER = r"""
import json, os, time
root = "/home/bazzite/grades"
fresh = time.time() - 10800
out = []
try:
    names = os.listdir(root)
except FileNotFoundError:
    names = []
for name in names:
    v = os.path.join(root, name, "GRADE-VERDICT.md")
    try:
        st = os.stat(v)
    except OSError:
        continue
    entry = {"dir": name, "mtime_ns": st.st_mtime_ns}
    if st.st_mtime >= fresh:
        try:
            with open(v) as f:
                entry["verdict"] = f.readline().strip()[:80]
        except (OSError, UnicodeError):
            entry["verdict"] = ""
        entry["package"] = None
        try:
            with open(os.path.join(root, name, "follow-on.json")) as f:
                fo = json.load(f)
            if isinstance(fo, dict) and isinstance(fo.get("package"), str):
                entry["package"] = fo["package"][:200]
        except Exception:
            pass
    out.append(entry)
print(json.dumps(out))
"""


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


def package_from_dir(name):
    n = name
    for _ in range(3):
        m = re.sub(r"-(grade|regrade\d*|r\d+)$", "", n)
        if m == n:
            break
        n = m
    return n or name


def list_host_local(root, host):
    base = os.path.join(root, "hosts", host, "grades")
    out = []
    try:
        names = os.listdir(base)
    except OSError:
        return out
    fresh = time.time() - DETAIL_WINDOW_SECS
    for name in names:
        v = os.path.join(base, name, VERDICT_NAME)
        try:
            st = os.stat(v)
        except OSError:
            continue
        entry = {"dir": name, "mtime_ns": st.st_mtime_ns}
        if st.st_mtime >= fresh:
            try:
                with open(v) as f:
                    entry["verdict"] = f.readline().strip()[:80]
            except (OSError, UnicodeError):
                entry["verdict"] = ""
            entry["package"] = None
            try:
                with open(os.path.join(base, name, "follow-on.json")) as f:
                    fo = json.load(f)
                if isinstance(fo, dict) and isinstance(fo.get("package"), str):
                    entry["package"] = fo["package"][:200]
            except Exception:
                pass
        out.append(entry)
    return out


def list_host_ssh(alias):
    target = SSH_TARGETS.get(alias, alias)
    try:
        out = subprocess.run(
            ["ssh", "-F", "/home/hatch/.ssh/config", "-o", "ConnectTimeout=8",
             "-o", "BatchMode=yes", target, "python3", "-"],
            input=REMOTE_LISTER, capture_output=True, text=True, timeout=30)
    except Exception as e:
        print("grade-scan: ssh error for %s: %s" % (alias, e), file=sys.stderr)
        return None
    if out.returncode != 0:
        print("grade-scan: ssh failed for %s (rc=%s)" % (alias, out.returncode),
              file=sys.stderr)
        return None
    try:
        data = json.loads(out.stdout)
    except ValueError:
        print("grade-scan: bad lister output for %s" % alias, file=sys.stderr)
        return None
    return data if isinstance(data, list) else None


def main():
    fixture = os.environ.get("GRADE_SCAN_LOCAL_ROOT", "")
    dry = os.environ.get("DRY", "0") == "1" and not fixture
    if fixture:
        dedupe_path = os.path.join(fixture, "dedupe.json")
    else:
        dedupe_path = os.environ.get(
            "GRADE_SCAN_DEDUPE",
            os.path.join(HOME, "hooks/state/lane-watcher-dispatch.grades.json"))

    cands = []
    complete_inventory = True
    for alias in SSH_TARGETS:
        if fixture:
            entries = list_host_local(fixture, alias)
        else:
            entries = list_host_ssh(alias)
        if entries is None:
            # Inconclusive for this host: skip it this run; its
            # finishes stay unchecked and are retried on later polls.
            complete_inventory = False
            continue
        for entry in entries:
            if not isinstance(entry, dict) or "dir" not in entry \
                    or "mtime_ns" not in entry:
                continue
            cands.append({
                "key": "grade:%s:%s:%s" % (alias, entry["dir"],
                                           entry["mtime_ns"]),
                "host": alias,
                "dir": entry["dir"],
                "mtime_ns": entry["mtime_ns"],
                "verdict": entry.get("verdict"),
                "package": entry.get("package"),
            })

    dedupe = load_json(dedupe_path)
    seeded = False
    if not isinstance(dedupe, dict) or not isinstance(dedupe.get("checked"), dict):
        if not complete_inventory:
            print("SILENT")
            return
        dedupe = {"checked": {c["key"]: {"result": "seed", "at": time.time()}
                              for c in cands}}
        seeded = True
    checked = dedupe["checked"]

    now = time.time()
    finishes = []
    fresh_reads = 0
    changed = seeded
    for cand in cands:
        if cand["key"] in checked:
            continue
        version_secs = cand["mtime_ns"] / 1e9 if cand["mtime_ns"] else 0
        if not version_secs or now - version_secs > FRESH_WINDOW_SECS:
            checked[cand["key"]] = {"result": "stale", "at": now}
            changed = True
            continue
        if fresh_reads >= MAX_FRESH_PER_RUN:
            continue
        verdict = cand["verdict"]
        if not isinstance(verdict, str) or not verdict.strip():
            continue
        fresh_reads += 1
        checked[cand["key"]] = {"result": verdict, "at": now}
        changed = True
        finishes.append({
            "package": cand["package"] or package_from_dir(cand["dir"]),
            "verdict": verdict,
            "identity": cand["key"],
            "host": cand["host"],
            "staging_dir": STAGING_ROOT + "/" + cand["dir"],
        })

    if changed and not dry:
        save_json(dedupe_path, dedupe)

    if finishes:
        print("WAKE " + json.dumps({"grade_finishes": finishes}))
    else:
        print("SILENT")


if __name__ == "__main__":
    main()
