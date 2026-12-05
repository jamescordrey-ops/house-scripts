#!/bin/bash
# Keepalive for the doorbell pull listener: start it from its home path
# if it is not running; exit quietly if it is. This is the whole job of
# the doorbell-watcher-keepalive runtime cron (every 5 minutes).
set -u
# Anchor on the python3 invocation so a shell that merely mentions the
# path (an operator command line, this script's own parent) never
# false-matches as "already running".
PATTERN='python3 .*workspace/doorbell-watcher/doorbell-listener\.py --follow'
STATE_DIR="$HOME/.local/state/doorbell-watcher"
mkdir -p "$STATE_DIR"
if pgrep -f "$PATTERN" >/dev/null 2>&1; then
    exit 0
fi
setsid nohup "$HOME/workspace/doorbell-watcher/run-listener.sh" \
    >> "$STATE_DIR/follower.out" 2>&1 < /dev/null &
sleep 3
if pgrep -f "$PATTERN" >/dev/null 2>&1; then
    echo "doorbell watcher started from home path (pid $(pgrep -f "$PATTERN" | head -1))"
    exit 0
fi
echo "doorbell watcher FAILED to start; see $STATE_DIR/follower.out" >&2
exit 1
