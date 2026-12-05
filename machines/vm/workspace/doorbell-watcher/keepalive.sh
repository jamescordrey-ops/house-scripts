#!/bin/bash
# Doorbell watcher keepalive (framework-trigger-2). Run by the
# doorbell-watcher-keepalive runtime cron every 5 minutes; also safe
# to run by hand. Jobs:
#   1. Refresh listener.env from THIS shell's egress credential. The
#      VM's tunnel-proxy credential rotates with the runtime and any
#      stored copy goes stale in minutes (measured 2026-11-15), so a
#      file written once can never sustain the watcher; the cron
#      worker's own session carries a fresh one.
#   2. Watcher not running -> start it from the home path.
#   3. Watcher running but stale (no wake in 600 s, or last wake
#      pulled 0 with pull failures in the recent log - the signature
#      of a dead proxy credential) -> restart it onto the fresh
#      credential. Dedupe state persists across restarts, so a
#      restart can never re-fire an old ring.
#   4. Otherwise exit 0 quietly.
set -u
WATCH_DIR="$HOME/workspace/doorbell-watcher"
STATE_DIR="$HOME/.local/state/doorbell-watcher"
LOG="$STATE_DIR/listener.log"
mkdir -p "$STATE_DIR"

TP="${TUNNEL_PROXY:-}"
if [ -z "$TP" ] && [ -n "${HTTPS_PROXY:-}" ]; then
    TP="${HTTPS_PROXY%:*}:3130"
fi
if [ -n "$TP" ]; then
    NEW=$(printf 'TUNNEL_PROXY=%s\n' "$TP")
    OLD=$(cat "$WATCH_DIR/listener.env" 2>/dev/null || true)
    if [ "$NEW" != "$OLD" ]; then
        printf '%s\n' "$NEW" > "$WATCH_DIR/listener.env.tmp"
        chmod 600 "$WATCH_DIR/listener.env.tmp"
        mv "$WATCH_DIR/listener.env.tmp" "$WATCH_DIR/listener.env"
    fi
fi

stale() {
    [ -f "$LOG" ] || return 0
    local last now pulled
    last=$(grep ' wake ' "$LOG" | tail -1)
    [ -n "$last" ] || return 0
    now=$(date +%s)
    # The listener touches a heartbeat at every wake and before each
    # cycle; a cycle can run for minutes after the wake line is
    # logged, so the heartbeat is the liveness signal when present.
    local hb="$STATE_DIR/heartbeat"
    if [ -f "$hb" ]; then
        local hb_epoch
        hb_epoch=$(stat -c %Y "$hb" 2>/dev/null || echo 0)
        if [ $((now - hb_epoch)) -gt 600 ]; then return 0; fi
    else
        local epoch=${last%% *}
        epoch=${epoch%.*}
        if [ $((now - epoch)) -gt 600 ]; then return 0; fi
    fi
    pulled=$(printf '%s' "$last" | grep -o 'pulled=[0-9]*' | cut -d= -f2)
    # A 'seed deferred' wake has no pulled= field; it means a pull
    # failed before seeding, the same dead-credential signature as
    # pulled=0 (grade finding F1, 2026-11-15).
    if printf '%s' "$last" | grep -q 'seed deferred'; then pulled=0; fi
    if [ "${pulled:-1}" = "0" ] && tail -5 "$LOG" | grep -q 'pull .* failed'; then
        return 0
    fi
    return 1
}

if pgrep -f 'python3 .*workspace/doorbell-watcher/doorbell-listener\.py --follow' >/dev/null 2>&1; then
    if stale; then
        pkill -f 'doorbell-listener\.py --follow' || true
        sleep 1
        exec "$WATCH_DIR/start-if-down.sh"
    fi
    exit 0
fi
exec "$WATCH_DIR/start-if-down.sh"
