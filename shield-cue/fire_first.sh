#!/usr/bin/env bash
# One-time manual fire of playlist item 1 (2026-11-07 sitcom night).
# Mirrors cue.sh fire_once for item n=1: URL is line 2*1+1 = 3 of /tmp/mix.m3u.
# Player selection (2026-11-09): first argument or PLAYER env, jp|vlc, default jp.
# jp = Just Player (original behavior). vlc = VLC, the FETCH-route player:
# Just Player cannot load the fetcher's growing files; VLC can.
set -eu
ADB="/home/server/platform-tools/adb -s 192.168.1.10:5555"
DIR=/tmp/shield-cue
PLAYER="${1:-${PLAYER:-jp}}"
URL=$(sed -n "3p" /tmp/mix.m3u)
if [ -z "$URL" ]; then echo "ERROR: no URL at line 3 of /tmp/mix.m3u" >&2; exit 3; fi
case "$URL" in *"'"*) echo "ERROR: URL contains a single quote" >&2; exit 3;; esac
case "$PLAYER" in
  jp)
    $ADB shell am force-stop com.brouken.player
    sleep 2
    timeout 20 $ADB shell "am start -a android.intent.action.VIEW -d '$URL' -n com.brouken.player/.PlayerActivity" >> "$DIR/fire.log" 2>&1
    ;;
  vlc)
    $ADB shell am force-stop com.brouken.player
    $ADB shell am force-stop org.videolan.vlc
    sleep 2
    timeout 20 $ADB shell "am start -a android.intent.action.VIEW -d '$URL' -n org.videolan.vlc/.StartActivity" >> "$DIR/fire.log" 2>&1
    ;;
  *)
    echo "ERROR: PLAYER must be jp or vlc (got '$PLAYER')" >&2; exit 3;;
esac
echo "fire issued for item 1"
