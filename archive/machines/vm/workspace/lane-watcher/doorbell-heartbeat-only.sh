#!/usr/bin/env bash
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"

STATE="$HOME/hooks/state/doorbell.state"
export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"

declare -A OLD NEW ALERT_EPOCH
if [[ -f "$STATE" ]]; then
  while IFS='=' read -r k v; do [[ -n "$k" ]] && OLD["$k"]="$v"; done < "$STATE"
fi

remote_grep_last() {
  # $1 ssh target, $2 log path, $3 pattern -> newest matching line, or ""
  ssh -F /home/hatch/.ssh/config -o ConnectTimeout=8 -o BatchMode=yes "$1" "grep -a '$3' $2 2>/dev/null | tail -n 1" 2>/dev/null || true
}

NOW=$(date +%s)
CHANGED=""
STALE_PAYLOAD=""
STALE_READ_FAILURES=""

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
  hbepoch=${hbline%%[. ]*}
  read_failed=0
  if [[ ! "$hbepoch" =~ ^[0-9]{1,18}$ ]]; then
    hbepoch=${OLD[hb_$host]:-}
    read_failed=1
  fi
  NEW["hb_$host"]="$hbepoch"
  NEW["hbal_$host"]="${OLD[hbal_$host]:-}"
  if [[ "$hbepoch" =~ ^[0-9]{1,18}$ ]] &&
     (( NOW - 10#$hbepoch > 900 )) &&
     [[ "${NEW[hbal_$host]}" != "$hbepoch" ]]; then
    age=$(( NOW - 10#$hbepoch ))
    STALE_PAYLOAD="${STALE_PAYLOAD:+$STALE_PAYLOAD,}\"$host\":$age"
    ALERT_EPOCH["$host"]="$hbepoch"
    if (( read_failed )); then
      STALE_READ_FAILURES="${STALE_READ_FAILURES:+$STALE_READ_FAILURES,}\"$host\""
    fi
  fi
done

# Cutover companion: ring-finish ownership moves to lane-watcher.
wake_status=0
if [[ -n "$STALE_PAYLOAD" ]]; then
  details=""
  if [[ -n "$STALE_READ_FAILURES" ]]; then
    details=",\"heartbeat_read_failed\":[$STALE_READ_FAILURES]"
  fi
  wake "doorbell heartbeat silent over 900s" "{\"stale_age_s\":{$STALE_PAYLOAD}$details}" || wake_status=$?
  if (( wake_status == 0 )); then
    for host in "${!ALERT_EPOCH[@]}"; do NEW["hbal_$host"]="${ALERT_EPOCH[$host]}"; done
  fi
fi

if [[ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]]; then
  : > "$STATE.tmp"
  for k in hh tc pc hb_hh hb_tc hb_pc hbal_hh hbal_tc hbal_pc; do echo "$k=${NEW[$k]:-}" >> "$STATE.tmp"; done
  mv "$STATE.tmp" "$STATE"
fi

if [[ -z "$STALE_PAYLOAD" ]]; then
  silent "doorbell heartbeat healthy or inconclusive" "{}"
fi
exit "$wake_status"
