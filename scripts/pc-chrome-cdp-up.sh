#!/usr/bin/env bash
# pc-chrome-cdp-up.sh: make sure James's unified Chrome is up with CDP on port 9222.
# Machine: James's PC (run on the PC as user bazzite).
# When to use: before any task that drives the PC's Chrome through CDP.
# ONE-BROWSER MODEL (2026-11-08): there is exactly one profile in play,
# ~/.var/app/com.google.Chrome/config/main-profile (a copy of his daily profile;
# the original google-chrome dir is kept untouched as fallback). His desktop
# launcher opens this same profile with the debug port, so if his Chrome is
# already open, CDP is already up and this script does nothing. The old
# chrome-debug twin profile is retired (archived 2026-11-08, do not revive).
# Agents ATTACH to the open browser in their own tabs; never spawn a second
# instance against this profile while it is open.
# Five's VM helper pc-chrome-up.sh does this same start plus the SSH forward.
# Dry run: pass --dry-run to print every step without starting Chrome.
set -u
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1
if curl -s --max-time 3 http://127.0.0.1:9222/json/version 2>/dev/null | grep -q Browser; then
  echo "CDP already up: $(curl -s --max-time 3 http://127.0.0.1:9222/json/version | grep -o '"Browser": *"[^"]*"')"
  exit 0
fi
if [ "$DRY" = 1 ]; then
  echo "DRY: launch flatpak Chrome with the main-profile dir and --remote-debugging-port=9222"
  echo "DRY: poll http://127.0.0.1:9222/json/version until it answers"
  exit 0
fi
export XDG_RUNTIME_DIR=/run/user/$(id -u)
export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus
export WAYLAND_DISPLAY=wayland-0
unset DISPLAY
DST="$HOME/.var/app/com.google.Chrome/config/main-profile"
nohup flatpak run com.google.Chrome --ozone-platform=wayland \
  --user-data-dir="$DST" --remote-debugging-address=127.0.0.1 \
  --remote-debugging-port=9222 > /tmp/chrome-main.log 2>&1 &
for i in $(seq 1 20); do
  sleep 2
  if curl -s --max-time 2 http://127.0.0.1:9222/json/version 2>/dev/null | grep -q Browser; then
    echo "CDP up: $(curl -s http://127.0.0.1:9222/json/version | grep -o '"Browser": *"[^"]*"')"
    exit 0
  fi
done
echo "Chrome did not come up; see /tmp/chrome-main.log on the PC."
exit 1
