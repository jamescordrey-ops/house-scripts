#!/usr/bin/env bash
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"
WATCH_DIR="${LANE_WATCH_DIR:-$HOME/workspace/lane-watcher}"
STATE_DIR="${LANE_WATCH_STATE:-$HOME/.local/state/lane-watcher}"
mkdir -p "$STATE_DIR"
exec 9>"$STATE_DIR/dispatch.lock"
flock -n 9 || exit 0
if [[ "${HATCH_HOOK_DRY_RUN:-0}" == 1 ]]; then
  silent 'lane dispatcher dry-run: no claims' '{}'
  exit 0
fi
PAYLOAD=$(python3 "$WATCH_DIR/dispatch.py" prepare --state-dir "$STATE_DIR")
if [[ -z "$PAYLOAD" ]]; then
  silent 'no lane judgment events' '{}'
  exit 0
fi
if [[ "${HATCH_HOOK_DRY_RUN:-0}" == 1 ]]; then
  # Never run this adapter in runtime dry-run: claims are durable.
  exit 1
fi
wake 'Lane judgment events: read event identities and watcher state' "$PAYLOAD"
printf '%s' "$PAYLOAD" | python3 "$WATCH_DIR/dispatch.py" ack --state-dir "$STATE_DIR"
