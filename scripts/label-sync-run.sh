#!/usr/bin/env bash
# label-sync-run.sh: refresh API balances, the Muse dashboard tile, and the picker price labels.
# Machine: Five's VM (run on the VM as Five). The daily Muse cron api-balances-daily does this
# every morning; this script is the same run by hand.
# When to use: after topping up a balance, or when a picker price label looks stale.
# It restarts only the agent service whose labels actually changed (label-sync.py handles that).
# Added: 2026-11-08 by Five (agent-improvement project).
# Dry run: pass --dry-run to print the steps without running them.
set -u
DIR="$HOME/workspace/home-dashboard"
if [ "${1:-}" = "--dry-run" ]; then
  echo "DRY: python3 $DIR/collect-balances.py"
  echo "DRY: python3 $DIR/label-sync.py"
  exit 0
fi
cd "$DIR" || exit 1
python3 collect-balances.py
python3 label-sync.py
