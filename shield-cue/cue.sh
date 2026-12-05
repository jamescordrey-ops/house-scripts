#!/usr/bin/env bash
# Halloween playlist cue script, ThinkCentre-local version (2026-11-01).
# Runs ON the ThinkCentre: adb is local, no ssh relay in the loop, and the
# script survives VM restarts. Polls the Shield media session every 5s;
# when an episode ends, fires the next URL from /tmp/mix.m3u
# (item n's URL is line 2n+1). Local-file playback parks PAUSED on the end
# frame, so a position frozen while paused for 36 straight polls (~3 min)
# also counts as ended.
set -u
ADB="/home/server/platform-tools/adb -s 192.168.1.10:5555"
DIR=/tmp/shield-cue
STATE="$DIR/state"
LOG="$DIR/cue.log"
TOTAL=${TOTAL:-0}

idx=$(cat "$STATE" 2>/dev/null || echo 1)
end_count=0
pause_stuck=0
last_pos=-1
grace_until=0
deadline=$(( $(date +%s) + 6*3600 ))

log(){ echo "$(date '+%F %T') $*" >> "$LOG"; }

if [ "$TOTAL" -lt 1 ]; then log "no TOTAL configured in run.conf; exiting"; exit 1; fi

get_state(){
  timeout 20 $ADB shell dumpsys media_session 2>/dev/null
}

is_playing(){
  local dump st
  dump=$(get_state)
  st=$(echo "$dump" | grep -oE 'PlaybackState \{[^}]*' | grep -oE 'state=[0-9]+' | head -1 | grep -oE '[0-9]+$')
  [ "$st" = "3" ] || [ "$st" = "6" ]
}

fire_once(){
  local n=$1 line=$(( 2*n + 1 )) URL
  URL=$(sed -n "${line}p" /tmp/mix.m3u)
  case "$URL" in *"'"*) return 3;; esac
  $ADB shell am force-stop com.brouken.player
  sleep 2
  timeout 20 $ADB shell "am start -a android.intent.action.VIEW -d '$URL' -n com.brouken.player/.PlayerActivity" >> "$DIR/fire.log" 2>&1
}

fire_next(){
  local n=$1 try chk
  for try in 1 2; do
    log "firing item $n (attempt $try)"
    fire_once "$n" || log "fire command error for item $n attempt $try"
    for chk in 1 2 3 4 5 6; do
      sleep 10
      if is_playing; then log "item $n verified playing"; return 0; fi
    done
    log "item $n not playing after attempt $try"
  done
  log "FIRE FAILED item $n after 2 attempts"
  return 1
}

log "cue start: current item $idx of $TOTAL"
while [ "$(date +%s)" -lt "$deadline" ]; do
  now=$(date +%s)
  dump=$(get_state)
  if echo "$dump" | grep -q 'package=com.brouken.player'; then
    st=$(echo "$dump" | grep -oE 'PlaybackState \{[^}]*' | grep -oE 'state=[0-9]+' | head -1 | grep -oE '[0-9]+$')
    pos=$(echo "$dump" | grep -oE 'position=[0-9]+' | head -1 | cut -d= -f2)
    case "$st" in
      3|6)
        end_count=0; pause_stuck=0; last_pos=${pos:--1}
        ;;
      2)
        if [ "${pos:--1}" = "$last_pos" ]; then pause_stuck=$((pause_stuck+1)); else pause_stuck=0; fi
        last_pos=${pos:--1}
        if [ "$pause_stuck" -ge 36 ]; then end_count=2; fi
        ;;
      *)
        end_count=$((end_count+1))
        ;;
    esac
  else
    end_count=$((end_count+1))
  fi

  if [ "$end_count" -ge 2 ] && [ "$now" -ge "$grace_until" ]; then
    if [ "$idx" -ge "$TOTAL" ]; then
      log "item $idx finished; playlist complete"
      pkill -f 'http[.]server 8901' || true
      echo done > "$DIR/done"
      exit 0
    fi
    idx=$((idx+1))
    echo "$idx" > "$STATE"
    fire_next "$idx" || true
    end_count=0; pause_stuck=0; last_pos=-1
    grace_until=$(( $(date +%s) + 120 ))
  fi
  sleep 5
done
log "deadline reached; exiting with item $idx still current"
