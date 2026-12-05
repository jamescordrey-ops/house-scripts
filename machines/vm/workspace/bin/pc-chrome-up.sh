#!/bin/bash
# Ensure the unified Chrome (main-profile) is running on bazzite-pc with CDP
# on 127.0.0.1:9222, and forwarded to VM :9222.
# One-browser build (2026-11-08): there is no separate debug profile anymore.
# If Chrome is already up (James may have it open), this only adds the forward.
set -e
LAUNCH='export XDG_RUNTIME_DIR=/run/user/$(id -u) DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus WAYLAND_DISPLAY=wayland-0; unset DISPLAY; nohup flatpak run com.google.Chrome --ozone-platform=wayland --user-data-dir=/home/bazzite/.var/app/com.google.Chrome/config/main-profile --remote-debugging-address=127.0.0.1 --remote-debugging-port=9222 > /tmp/chrome-main.log 2>&1 & for i in $(seq 1 25); do sleep 2; curl -s --max-time 2 http://127.0.0.1:9222/json/version | grep -q Browser && break; done'
if ! ~/workspace/bin/pclinux-ts-ssh.sh 'curl -s --max-time 3 http://127.0.0.1:9222/json/version | grep -q Browser' 2>/dev/null; then
  ~/workspace/bin/pclinux-ts-ssh.sh "$LAUNCH"
fi
if ! curl -s --max-time 3 http://127.0.0.1:9222/json/version | grep -q Browser; then
  export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"
  (ssh -F /home/hatch/.ssh/config -L 9222:127.0.0.1:9222 -N pclinux-ts > /tmp/cdp-fwd.log 2>&1 &)
  sleep 4
fi
curl -s --max-time 4 http://127.0.0.1:9222/json/version | grep Browser
