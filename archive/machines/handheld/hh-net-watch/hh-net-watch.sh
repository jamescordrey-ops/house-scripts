#!/bin/bash
# hh-net-watch: on-handheld network state logger.
# Samples every 20s; appends a line only when something changes
# (connectivity, route, ping results, or signal moves >= 3 dBm),
# plus a heartbeat line every 30 minutes regardless.
LOG=/var/home/bazzite/hh-net-watch/hh-net-watch.log
TC_LAN=192.168.1.10
mkdir -p "$(dirname "$LOG")"
prev=""
last_beat=0
last_sig=-999
while true; do
  now=$(date +%s)
  ts=$(date '+%Y-%m-%d %H:%M:%S %Z')
  conn=$(nmcli -t -f STATE,CONNECTIVITY general 2>/dev/null | paste -sd, -)
  gw=$(ip route show default 2>/dev/null | awk '{print $3; exit}')
  dev=$(ip route show default 2>/dev/null | awk '{print $5; exit}')
  link=$(iw dev "$dev" link 2>/dev/null)
  bssid=$(printf "%s" "$link" | grep -oE "([0-9a-f]{2}:){5}[0-9a-f]{2}" | head -1)
  sig=$(printf '%s' "$link" | awk '/signal:/{print $2}')
  freq=$(printf '%s' "$link" | awk '/freq:/{print $2}')
  ssid=$(printf '%s' "$link" | awk '/SSID:/{print $2}')
  if [ -n "$gw" ] && ping -c1 -W2 "$gw" >/dev/null 2>&1; then pgw=ok; else pgw=FAIL; fi
  if ping -c1 -W2 "$TC_LAN" >/dev/null 2>&1; then ptc=ok; else ptc=FAIL; fi
  state="conn=$conn gw=$gw dev=$dev bssid=$bssid ssid=$ssid freq=$freq sig=$sig ping_gw=$pgw ping_tc=$ptc"
  sig_changed=0
  if [ -n "$sig" ] && [ "$last_sig" != "-999" ]; then
    d=$(( sig - last_sig )); [ $d -lt 0 ] && d=$(( -d ))
    [ $d -ge 3 ] && sig_changed=1
  fi
  [ -n "$sig" ] && last_sig=$sig
  base_state=$(printf '%s' "$state" | sed 's/sig=[^ ]*/sig=X/')
  base_prev=$(printf '%s' "$prev" | sed 's/sig=[^ ]*/sig=X/')
  if [ "$base_state" != "$base_prev" ] || [ $sig_changed -eq 1 ]; then
    echo "$ts $state" >> "$LOG"
    prev="$state"
    last_beat=$now
  elif [ $(( now - last_beat )) -ge 1800 ]; then
    echo "$ts HEARTBEAT $state" >> "$LOG"
    last_beat=$now
  fi
  sleep 20
done
