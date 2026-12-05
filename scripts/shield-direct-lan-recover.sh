#!/usr/bin/env bash
# Recover ThinkCentre Shield ADB when a dead Tailscale relay masks the LAN IP.
# Run on the ThinkCentre as server with sudo available. First confirm that
# the relay backend times out and that the Shield responds on its LAN port
# from the PC. Do not run during an active playlist. No persistent unit
# changes: a successful switch uses the LAN until the relay is started again.
set -eu
adb=/home/server/platform-tools/adb
ip=192.168.1.10
serial=$ip:5555
relay=shield-ts-relay.service
if systemctl is-active --quiet shield-cue.service; then
  printf '%s
' 'Cue service is active; leaving the route alone.' >&2
  exit 1
fi
systemctl is-active --quiet "$relay"
ip route get "$ip" | grep -q 'dev lo '
sudo systemctl stop "$relay"
trap 'sudo systemctl start "$relay"' EXIT
sudo ip addr del "$ip/32" dev lo
ip route get "$ip"
"$adb" disconnect "$serial"
timeout 7 "$adb" connect "$serial"
for i in 1 2 3 4; do
  if "$adb" -s "$serial" get-state 2>/dev/null | grep -qx device; then
    printf '%s
' 'Direct Shield ADB ready.'
    trap - EXIT
    exit 0
  fi
  sleep 1
done
"$adb" devices
exit 1
