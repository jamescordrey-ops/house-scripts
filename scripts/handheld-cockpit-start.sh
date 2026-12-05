#!/usr/bin/env bash
# handheld-cockpit-start.sh: start the Cockpit container on the handheld if it is down.
# Machine: handheld (run on the handheld as user bazzite).
# When to use: after every handheld reboot, and whenever Cockpit (port 9090) does not answer.
# The container does NOT auto-restart after a reboot. That is the gotcha this script exists for.
# Added: 2026-11-08 by Five (agent-improvement project).
# Dry run: pass --dry-run to print every step without starting anything.
set -u
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1
if podman ps --format '{{.Names}}' 2>/dev/null | grep -qx cockpit-ws; then
  echo "cockpit-ws is already running."
else
  if [ "$DRY" = 1 ]; then
    echo "DRY: podman start cockpit-ws"
  else
    if ! podman ps -a --format '{{.Names}}' 2>/dev/null | grep -qx cockpit-ws; then
      echo "No cockpit-ws container exists on this box. It was created with podman run/compose during the handheld build; recreate it from the handheld project notes, not from this script."
      exit 1
    fi
    podman start cockpit-ws || exit 1
    sleep 2
  fi
fi
if [ "$DRY" = 1 ]; then
  echo "DRY: curl -k https://127.0.0.1:9090/ expecting an HTTP answer"
  exit 0
fi
code=$(curl -ks -o /dev/null -w "%{http_code}" --max-time 5 https://127.0.0.1:9090/) || code=000
echo "Cockpit on 9090: HTTP $code"
[ "$code" != "000" ] || { echo "Cockpit still not answering."; exit 1; }
echo "Cockpit is up."
