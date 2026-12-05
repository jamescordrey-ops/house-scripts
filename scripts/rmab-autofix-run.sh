#!/usr/bin/env bash
# rmab-autofix-run.sh: run the ReadMeABook stuck-request autofix once, by hand.
# Machine: ThinkCentre (run on the ThinkCentre as user server).
# When to use: a ReadMeABook request looks stuck and you do not want to wait for the daily cron.
# The daily cron rmab-stuck-request-autofix already runs this every morning; this is the manual run.
# The autofix file is a golden copy; the watchdog restores it if it drifts. Never edit it in place.
# Added: 2026-11-08 by Five (agent-improvement project).
# Dry run: pass --dry-run to print the command without running the fix.
set -u
if [ "${1:-}" = "--dry-run" ]; then
  echo "DRY: python3 /srv/archive/audiobook-stack/rmab-autofix.py"
  exit 0
fi
python3 /srv/archive/audiobook-stack/rmab-autofix.py
