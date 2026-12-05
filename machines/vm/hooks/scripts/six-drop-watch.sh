#!/usr/bin/env bash
# Six drop watch: poll the ThinkCentre relay-drop event log (drop-watch.sh's
# drops.jsonl) over Five's outbound SSH route and wake Five on each new
# drop from Six. Dedupe is by drop file name, kept in
# ~/hooks/state/six-drop.state (one name per line). First ever poll seeds
# the baseline and never wakes on history. Modelled on six-relay-watch.sh.
set -uo pipefail
source "$HATCH_HOOK_RUNTIME"

STATE="$HOME/hooks/state/six-drop.state"
mkdir -p "$HOME/hooks/state"
export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"

REMOTE_LOG=/srv/archive/windmill-stack/relay-drop/events/drops.jsonl
if ! JSON=$(ssh -F /home/hatch/.ssh/config -o ConnectTimeout=8 -o BatchMode=yes \
  server@thinkcentre-ts "tail -n 200 $REMOTE_LOG 2>/dev/null" 2>/dev/null \
  | jq -sc '[.[] | select(.event == "relay-drop" and .from != "five")
             | {file: .file, from: .from, ok: .ok, subject: .subject, ts: .ts}]' 2>/dev/null) \
    || [[ -z "$JSON" || "$JSON" == "null" ]]; then
  log "six drop fetch inconclusive" '{}'
  silent "thinkcentre unreachable or no answer this poll" '{}'
  exit 0
fi

FILES=$(printf '%s' "$JSON" | jq -r '.[].file')

# First ever poll: establish the baseline only, never wake on history.
if [[ ! -f "$STATE" ]]; then
  if [[ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]]; then
    if [[ -n "$FILES" ]]; then printf '%s\n' "$FILES" > "$STATE.tmp"; else : > "$STATE.tmp"; fi
    mv "$STATE.tmp" "$STATE"
  fi
  COUNT=$(printf '%s' "$JSON" | jq -r 'length')
  log "six drop baseline seeded" "{\"known_events\": $COUNT}"
  silent "baseline seeded, no wake on history" '{}'
  exit 0
fi

NEWFILES=$(printf '%s\n' "$FILES" | grep -vxFf "$STATE" || true)

# Union the current names into state (bounded by the 200-line tail).
if [[ "${HATCH_HOOK_DRY_RUN:-0}" != "1" && -n "$FILES" ]]; then
  { cat "$STATE"; printf '%s\n' "$FILES"; } | sort -u > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"
fi

if [[ -n "$NEWFILES" ]]; then
  NEWJSON=$(printf '%s' "$JSON" | jq -c --arg names "$NEWFILES" \
    '[.[] | select(.file as $f | ($names | split("\n") | index($f)))]')
  PAYLOAD=$(jq -cn --argjson drops "$NEWJSON" '{new_drops: $drops}')
  log "six drop new drop from Six" "$PAYLOAD"
  wake "New Six drop on the relay channel" "$PAYLOAD"
else
  silent "no new Six drops" '{}'
fi
