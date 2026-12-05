#!/usr/bin/env python3
"""Golden-script watchdog (Five, 2026-11-08).

Each run pulls the house-scripts clone (read-only deploy key), then compares
every live file in the manifest against its golden copy. A drifted or missing
live file is restored from the golden copy and the restore is logged to
/srv/golden/watchdog.log. Runs as root from a systemd timer (5 min).

Installed copy: /usr/local/sbin/golden-watchdog.py (root-owned).
Source of truth: house-scripts repo, watchdog/golden-watchdog.py.
Edit the repo copy via the PC, then reinstall this file.
"""
import datetime
import hashlib
import os
import shutil
import subprocess
import sys

REPO = "/srv/golden/repo"
MANIFEST = os.path.join(REPO, "watchdog", "manifest.tsv")
LOG = "/srv/golden/watchdog.log"
KEY = "/srv/golden/deploy_key"


def log(msg):
    line = f"{datetime.datetime.now():%F %T} {msg}"
    try:
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass
    print(line)


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    env = dict(os.environ)
    env["GIT_SSH_COMMAND"] = (
        f"ssh -i {KEY} -o IdentitiesOnly=yes -o BatchMode=yes"
    )
    r = subprocess.run(
        ["git", "-C", REPO, "pull", "--ff-only", "-q"],
        env=env, capture_output=True, text=True, timeout=120,
    )
    if r.returncode != 0:
        log("PULL FAILED (continuing with last pulled state): "
            + r.stderr.strip()[:200])
    with open(MANIFEST) as f:
        rows = [ln.strip() for ln in f]
    for raw in rows:
        if not raw or raw.startswith("#"):
            continue
        live, rel, mode = raw.split("\t")
        golden = os.path.join(REPO, rel)
        if not os.path.exists(golden):
            log(f"MANIFEST ERROR: golden missing for {live} ({rel})")
            continue
        if not os.path.exists(live) or sha(live) != sha(golden):
            shutil.copyfile(golden, live)
            os.chmod(live, int(mode, 8))
            try:
                shutil.chown(live, "server", "server")
            except (LookupError, PermissionError, OSError):
                pass
            log(f"RESTORED {live} from golden {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
