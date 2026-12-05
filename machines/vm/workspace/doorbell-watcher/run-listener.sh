#!/bin/bash
# Doorbell pull listener launcher (framework-trigger-2).
# Everything the watcher needs lives in the home tree:
#   program:  ~/workspace/doorbell-watcher/doorbell-listener.py
#   config:   ~/workspace/doorbell-watcher/listener.env (TUNNEL_PROXY)
#   state:    ~/.local/state/doorbell-watcher/ (dedupe state + logs)
set -u
WATCH_DIR="$HOME/workspace/doorbell-watcher"
STATE_DIR="$HOME/.local/state/doorbell-watcher"
mkdir -p "$STATE_DIR"
set -a
# shellcheck disable=SC1091
. "$WATCH_DIR/listener.env"
set +a
export DOORBELL_STATE_DIR="$STATE_DIR"
exec /usr/bin/python3 "$WATCH_DIR/doorbell-listener.py" --follow
