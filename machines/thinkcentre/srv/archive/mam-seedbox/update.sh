#!/bin/sh
# MaM dynamic seedbox updater: registers the home WAN IP with MyAnonAMouse.
# No VPN since 2026-11-29: the ThinkCentre host itself is the seedbox egress.
# Logs one line per change or failure. Never logs the cookie.
DIR=/srv/archive/mam-seedbox
COOKIE_FILE=$DIR/mam_id
STATE_FILE=$DIR/state.txt
LOG=$DIR/update.log
IP=$(curl -s https://api.ipify.org 2>/dev/null)
if [ -z "$IP" ]; then echo "$(date -Is) no exit IP (network down?)" >> "$LOG"; exit 1; fi
LAST=$(cat "$STATE_FILE" 2>/dev/null)
if [ "$IP" = "$LAST" ]; then exit 0; fi
COOKIE=$(cat "$COOKIE_FILE")
RESP=$(curl -s -b "mam_id=$COOKIE" "https://t.myanonamouse.net/json/dynamicSeedbox.php")
PARSED=$(printf '%s' "$RESP" | python3 -c "import sys,json
try:
    d=json.load(sys.stdin)
    print(str(d.get('Success'))+'|'+str(d.get('msg','')))
except Exception:
    print('ERR|unparseable')")
OK=${PARSED%%|*}; MSG=${PARSED#*|}
if [ "$OK" = "True" ]; then
  printf '%s' "$IP" > "$STATE_FILE"
  echo "$(date -Is) registered $IP ($MSG)" >> "$LOG"
else
  echo "$(date -Is) FAILED for $IP: $MSG" >> "$LOG"
  exit 1
fi
