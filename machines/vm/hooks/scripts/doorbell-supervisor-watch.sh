#!/usr/bin/env bash
# Watch: is the doorbell listener's systemd supervisor still installed?
# A VM replacement wipes /etc, taking the supervisor with it; the unit
# sources survive in ~/workspace/doorbell-watcher/. Stay silent while
# the supervisor is installed and active; wake an agent to reinstall
# it when it is gone.
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"

UNIT_DIR=/etc/systemd/system
missing=""
[ -f "$UNIT_DIR/doorbell-listener-supervisor.timer" ] || missing="timer-file"
[ -f "$UNIT_DIR/doorbell-listener-supervisor.service" ] || missing="${missing:+$missing,}service-file"
if [ -z "$missing" ] && ! systemctl is-enabled doorbell-listener-supervisor.timer >/dev/null 2>&1; then
    missing="not-enabled"
fi
if [ -z "$missing" ] && ! systemctl is-active doorbell-listener-supervisor.timer >/dev/null 2>&1; then
    missing="not-active"
fi

if [ -n "$missing" ]; then
    wake "doorbell supervisor missing: $missing" "{\"missing\":\"$missing\"}"
else
    silent "supervisor timer installed, enabled, active" '{}'
fi
