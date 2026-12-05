#!/bin/bash
# handheld-watch: probe the ONEXPLAYER handheld from the ThinkCentre every 60s.
# Checks: LAN ping (192.168.1.10) + tailscale ping (100.64.0.1, real liveness,
# not the status listing, which shows stale "active" for dead peers).
# Logs ONLY state transitions (plus watcher start lines) to handheld-watch.log.
LOG=/srv/archive/windmill-stack/handheld-watch.log
STATE=/srv/archive/windmill-stack/handheld-watch.state
LAN=192.168.1.10
TS=100.64.0.1
stamp() { date "+%Y-%m-%d %H:%M:%S %Z"; }
probe() {
  local lan tsp
  if ping -c1 -W2 "$LAN" >/dev/null 2>&1; then lan=up; else lan=down; fi
  if tailscale ping -c1 --timeout 4s "$TS" >/dev/null 2>&1; then tsp=pong; else tsp=timeout; fi
  echo "lan=$lan tailscale=$tsp"
}
echo "$(stamp) WATCHER-START on thinkcentre (probe interval 60s, v2 tailscale-ping)" >> "$LOG"
prev=""
[ -f "$STATE" ] && prev=$(cat "$STATE")
while true; do
  cur=$(probe)
  if [ "$cur" != "$prev" ]; then
    if [ -z "$prev" ]; then
      echo "$(stamp) STATE(initial) $cur" >> "$LOG"
    else
      echo "$(stamp) TRANSITION $prev -> $cur" >> "$LOG"
    fi
    echo "$cur" > "$STATE"
    prev="$cur"
  fi
  sleep 60
done
