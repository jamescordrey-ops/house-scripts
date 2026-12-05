#!/usr/bin/env bash
set -euo pipefail
WATCH_DIR="${LANE_WATCH_DIR:-$HOME/workspace/lane-watcher}"
STATE_DIR="${LANE_WATCH_STATE:-$HOME/.local/state/lane-watcher}"
mkdir -p -m 700 "$STATE_DIR"
exec 9>"$STATE_DIR/keepalive.lock"
flock 9
exec python3 "$WATCH_DIR/process_control.py" stop
