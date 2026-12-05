#!/usr/bin/env bash
# shield-cue-start.sh: load a playlist into the Shield cue chain and start the cue service.
# Machine: ThinkCentre (run on the ThinkCentre as user server).
# When to use: starting a Shield playlist built with the AIOStreams search route.
# It writes mix.m3u and run.conf in /srv/shield-cue and starts shield-cue.service.
# It NEVER edits cue.sh or fire_first.sh (no-rewrite rule; golden copies auto-restore).
# Usage: shield-cue-start.sh PLAYLIST_FILE [TOTAL]   (TOTAL defaults to half the line count, rounded up)
# Added: 2026-11-08 by Five (agent-improvement project).
# Dry run: pass --dry-run as the first argument to print every step without changing anything.
set -eu
DRY=0
if [ "${1:-}" = "--dry-run" ]; then DRY=1; shift; fi
SRC=${1:-}
TOTAL=${2:-}
if [ -z "$SRC" ] || [ ! -f "$SRC" ]; then
  echo "Usage: shield-cue-start.sh [--dry-run] PLAYLIST_FILE [TOTAL]"; exit 1
fi
if [ -z "$TOTAL" ]; then
  lines=$(awk 'length { count++ } END { print count+0 }' < "$SRC")
  TOTAL=$(( (lines + 1) / 2 ))
fi
if [[ ! $TOTAL =~ ^0*[1-9][0-9]*$ ]]; then
  echo "TOTAL must be a positive item count." >&2
  exit 1
fi
if [ "$DRY" = 1 ]; then
  echo "DRY: cp $SRC /srv/shield-cue/mix.m3u"
  echo "DRY: write TOTAL=$TOTAL to /srv/shield-cue/run.conf"
  echo "DRY: reset /srv/shield-cue/state to item 1"
  echo "DRY: sudo systemctl start shield-cue.service"
  echo "DRY: systemctl is-active shield-cue.service"
  exit 0
fi
cp -- "$SRC" /srv/shield-cue/mix.m3u
printf 'TOTAL=%s\n' "$TOTAL" > /srv/shield-cue/run.conf
printf '1\n' > /srv/shield-cue/state
sudo -n systemctl start shield-cue.service
sleep 2
state=$(systemctl is-active shield-cue.service || true)
echo "shield-cue.service: $state (TOTAL=$TOTAL)"
[ "$state" = "active" ] || { echo "Service did not stay active; check: journalctl -u shield-cue -n 30"; exit 1; }
echo "Cue chain running. A playlist is not set up until this service is confirmed active, which it now is."
