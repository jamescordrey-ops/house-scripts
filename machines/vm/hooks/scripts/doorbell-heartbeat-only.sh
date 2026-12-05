#!/usr/bin/env bash
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"

STATE="$HOME/hooks/state/doorbell.state"
export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"

declare -A OLD NEW
if [[ -f "$STATE" ]]; then
  while IFS='=' read -r k v; do [[ -n "$k" ]] && OLD["$k"]="$v"; done < "$STATE"
fi

remote_grep_last() {
  # $1 ssh target, $2 log path, $3 pattern -> newest matching line, or ""
  ssh -F /home/hatch/.ssh/config -o ConnectTimeout=8 -o BatchMode=yes "$1" "grep -a '$3' $2 2>/dev/null | tail -n 1" 2>/dev/null || true
}

NOW=$(date +%s)
CHANGED=""
STALE=""
STALE_PAYLOAD=""

for host in hh tc pc; do
  case "$host" in
    hh) target="bazzite@handheld-ts"; path="/var/log/doorbell/ring.log" ;;
    tc) target="server@thinkcentre-ts"; path="/var/log/doorbell/ring.log" ;;
    pc) target="bazzite@pclinux-ts"; path="/home/bazzite/.local/state/doorbell/ring.log" ;;
  esac

  # Ring signature: newest RING line only. ring.log also carries HEARTBEAT
  # lines every 5 min (D1 deploy, 2026-11-14); keying on the last line
  # overall would wake on every heartbeat.
  line=$(remote_grep_last "$target" "$path" ' RING ')
  if [[ -z "$line" ]]; then
    log "host unreachable or no ring log" "{\"host\":\"$host\"}"
    NEW["$host"]="${OLD[$host]:-}"
  else
    sig=$(printf %s "$line" | md5sum | cut -d' ' -f1)
    NEW["$host"]="$sig"
    if [[ -n "${OLD[$host]:-}" && "${OLD[$host]}" != "$sig" ]]; then
      CHANGED="${CHANGED:+$CHANGED,}$host"
    fi
  fi

  # Heartbeat freshness: a watcher that stops beating is a doorbell failure,
  # reported as itself, never as a lane finish. Alert once per silent
  # heartbeat epoch (hbal_<host> remembers the epoch already alerted on).
  hbline=$(remote_grep_last "$target" "$path" ' HEARTBEAT ')
  hbstamp=${hbline%%[[:space:]]*}
  if [[ "$hbstamp" =~ ^([0-9]{1,12})(\.[0-9]+)?$ ]]; then
    hbepoch=${BASH_REMATCH[1]}
    NEW["hb_$host"]="$hbepoch"
    age=$(( NOW - 10#$hbepoch ))
    if [[ "$age" -gt 900 && "${OLD[hbal_$host]:-}" != "$hbepoch" ]]; then
      STALE="${STALE:+$STALE,}$host"
      STALE_PAYLOAD="${STALE_PAYLOAD:+$STALE_PAYLOAD,}\"$host\":$age"
      NEW["hbal_$host"]="$hbepoch"
    else
      NEW["hbal_$host"]="${OLD[hbal_$host]:-}"
    fi
  else
    NEW["hb_$host"]="${OLD[hb_$host]:-}"
    NEW["hbal_$host"]="${OLD[hbal_$host]:-}"
  fi
done

if [[ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]]; then
  : > "$STATE.tmp"
  for k in hh tc pc hb_hh hb_tc hb_pc hbal_hh hbal_tc hbal_pc; do echo "$k=${NEW[$k]:-}" >> "$STATE.tmp"; done
  mv "$STATE.tmp" "$STATE"
fi

# Cutover companion: ring-finish ownership moves to lane-watcher.
# Keep the original heartbeat epoch dedupe and source reads intact.
if [[ -n "$STALE" ]]; then
  wake "doorbell heartbeat silent over 900s" "{\"stale_age_s\":{$STALE_PAYLOAD}}"
else
  silent "doorbell heartbeat healthy or inconclusive" "{}"
fi
