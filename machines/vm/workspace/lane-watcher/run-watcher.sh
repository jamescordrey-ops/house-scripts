#!/usr/bin/env bash
set -euo pipefail
umask 077
WATCH_DIR="${LANE_WATCH_DIR:-$HOME/workspace/lane-watcher}"
STATE_DIR="${LANE_WATCH_STATE:-$HOME/.local/state/lane-watcher}"
export PATH="$HOME/workspace/bin:$PATH"
if [[ -z "${TUNNEL_PROXY:-}" && -n "${HTTPS_PROXY:-}" ]]; then
  export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"
fi
exec python3 "$WATCH_DIR/lane_watcher.py" --config "$WATCH_DIR/watcher-config.json" --state-dir "$STATE_DIR" --follow
