#!/usr/bin/env bash
set -euo pipefail
WATCH_DIR="${LANE_WATCH_DIR:-$HOME/workspace/lane-watcher}"
STATE_DIR="${LANE_WATCH_STATE:-$HOME/.local/state/lane-watcher}"
mkdir -p "$STATE_DIR"
exec 9>"$STATE_DIR/keepalive.lock"
flock -n 9 || exit 0
exec python3 "$WATCH_DIR/process_control.py" keepalive
