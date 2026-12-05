#!/bin/bash
# Hold an idle-block lock while AC power is connected, so the handheld
# never idle-sleeps on the charger. Manual suspend still works.
LOCKPID=""
stop_inhibitor() {
  if [ -n "$LOCKPID" ]; then
    kill "$LOCKPID" 2>/dev/null || true
    wait "$LOCKPID" 2>/dev/null || true
    LOCKPID=""
  fi
}
trap stop_inhibitor EXIT
trap 'exit 0' TERM INT

while true; do
  AC=0
  for f in /sys/class/power_supply/*/online; do
    if [ -f "$f" ] && [ "$(cat "$f" 2>/dev/null)" = "1" ]; then AC=1; fi
  done
  if [ -n "$LOCKPID" ] && ! kill -0 "$LOCKPID" 2>/dev/null; then
    wait "$LOCKPID" 2>/dev/null || true
    LOCKPID=""
  fi
  if [ "$AC" = "0" ]; then
    stop_inhibitor
  elif [ -z "$LOCKPID" ]; then
    systemd-inhibit --what=sleep --mode=block --who=muse-ac-awake --why="Stay awake while plugged in" sleep infinity &
    LOCKPID=$!
  fi
  sleep 20
done
