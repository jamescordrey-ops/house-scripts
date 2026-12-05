#!/bin/bash
# Failsafe for the 6 GHz BSSID pin on "Dana James5".
# If the gateway is unreachable on 4 consecutive checks (~12 min),
# clear the BSSID pin and reconnect, restoring normal roaming.
set -e
STATE=/var/home/bazzite/hh-net-watch/failsafe-count
LOG=/var/home/bazzite/hh-net-watch/hh-net-watch.log
GW=$(ip route show default 2>/dev/null | awk '{print $3; exit}')
if [ -n "$GW" ] && ping -c1 -W2 "$GW" >/dev/null 2>&1; then
  echo 0 > "$STATE"
  exit 0
fi
n=$(cat "$STATE" 2>/dev/null || echo 0)
case $n in
  0|1|2|3|4) ;;
  *) n=0 ;;
esac
n=$((n < 4 ? n + 1 : 4))
echo "$n" > "$STATE"
if [ "$n" -ge 4 ]; then
  if ! nmcli connection modify "Dana James5" 802-11-wireless.bssid "" 2>/dev/null; then
    echo "$(date '+%Y-%m-%d %H:%M:%S %Z') FAILSAFE: could not clear BSSID pin" >> "$LOG"
    exit 1
  fi
  nmcli device disconnect wlp2s0 >/dev/null 2>&1 || true
  sleep 5
  if ! nmcli connection up "Dana James5" >/dev/null 2>&1; then
    echo "$(date '+%Y-%m-%d %H:%M:%S %Z') FAILSAFE: could not reconnect after clearing BSSID pin" >> "$LOG"
    exit 1
  fi
  echo "$(date '+%Y-%m-%d %H:%M:%S %Z') FAILSAFE: gateway unreachable $n checks, BSSID pin cleared, reconnected" >> "$LOG"
  echo 0 > "$STATE"
fi
