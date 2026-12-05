#!/usr/bin/env python3
"""Read-only, local Linux claim probe. Exit 0 claimed, 1 free, 2 invalid/error."""
import argparse
import math
import os
from pathlib import Path
import re
import sys
import time


STALE_SECONDS = 2700  # sweep-watch.py's existing freshness window
KNOWN_ROOTS = (
    Path('/home/bazzite/claude-jobs'),
    Path('/var/home/hermes/agent-browser-phase1'),
    Path('/home/bazzite/codex-jobs'),
    *(Path('/home/bazzite/codex-jobs-seat%d' % n) for n in range(2, 8)),
    Path('/home/altagent/work/agent-browser'),
)


def resolve_roots(value):
    # A bare ID is a direct child of a known root; check every collision.
    if '/' not in value and value not in ('.', '..'):
        return [p.resolve() for base in KNOWN_ROOTS
                if (p := base / value).is_dir()]
    root = Path(value).resolve()
    return [root] if root.is_dir() else []


def ancestors():
    excluded = set()
    pid = os.getpid()
    while pid and pid not in excluded:
        excluded.add(pid)
        try:
            stat = Path('/proc/%d/stat' % pid).read_text()
            pid = int(stat[stat.rfind(')') + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            # Never fall back to including the immediate caller.
            excluded.add(os.getppid())
            break
    return excluded


def worker_running(roots):
    excluded = ancestors()
    # /home and /var/home may name the same directory on the handheld.
    paths = set(str(root) for root in roots)
    for root in roots:
        if str(root).startswith('/var/home/'):
            paths.add(str(root)[4:])
    pattern = re.compile(r'(?<![\w./-])(?:' +
                         '|'.join(re.escape(p) for p in paths) +
                         r')(?=$|[/\s\x00\x22\x27])')
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit() or int(entry.name) in excluded:
            continue
        try:
            command = (entry / 'cmdline').read_bytes().decode(errors='surrogateescape')
        except (FileNotFoundError, ProcessLookupError):
            continue  # Process exited during the snapshot.
        if pattern.search(command):
            return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job_root', help='job directory path or bare package/job ID')
    parser.add_argument('--stale-seconds', type=float, default=STALE_SECONDS)
    args = parser.parse_args()
    if not math.isfinite(args.stale_seconds) or args.stale_seconds < 0:
        parser.error('--stale-seconds must be finite and nonnegative')
    try:
        roots = resolve_roots(args.job_root)
        if not roots:
            print('free')
            return 2
        fresh = False
        for root in roots:
            try:
                fresh |= time.time() - (root / 'status.txt').stat().st_mtime <= args.stale_seconds
            except FileNotFoundError:
                pass
        claimed = fresh or worker_running(roots)
        print('claimed' if claimed else 'free')
        return 0 if claimed else 1
    except OSError as exc:
        print('lane_claim: %s' % exc, file=sys.stderr)
        return 2  # An unreadable process table must not grant a false free verdict.


if __name__ == '__main__':
    sys.exit(main())
