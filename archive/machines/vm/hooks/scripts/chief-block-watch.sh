#!/usr/bin/env bash
set -uo pipefail
source "$HATCH_HOOK_RUNTIME"

# Chief-block watcher (James, 2026-11-16): a chief writes its
# CHIEF-REPORT the moment it blocks or stops a worker, and Five must
# know the same hour, not at the next 15-minute sweep. This polls all
# chief homes (Seven on the PC, Eight on the handheld, Seven's
# second home on the handheld under chief-seven, Eight's second
# home on the PC under chief-eight, and the chief-nine and
# chief-ten homes on both the handheld and the PC) for new or changed
# CHIEF-REPORT files and wakes Five when one appears.

STATE="$HOME/hooks/state/chief-block-watch.state"
mkdir -p "$HOME/hooks/state"

export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"

# List every CHIEF-REPORT file under all chief homes as
# "host<TAB>mtime<TAB>path". Each watched root carries its own label,
# so its baseline lines are tracked (and preserved across a missed
# poll) independently. Track which labels actually answered so a
# host or root that is down for one poll does not lose its baseline.
LIST=""
OKHOSTS=""
fetch_root() {
  # $1 = ssh host, $2 = baseline label, $3 = remote dir
  local out
  out=$(ssh -F /home/hatch/.ssh/config -o ConnectTimeout=10 -o BatchMode=yes "$1" \
    "find $3 -name \"CHIEF-REPORT*\" -type f -printf \"%T@\t%p\n\" 2>/dev/null" 2>/dev/null) || out=""
  if [[ -n "$out" ]]; then
    OKHOSTS+="$2 "
    while IFS= read -r line; do
      [[ -n "$line" ]] && LIST+="$2"$'\t'"$line"$'\n'
    done <<< "$out"
  fi
}
fetch_root pclinux-ts pc /home/bazzite/chief
fetch_root handheld-ts handheld /home/bazzite/chief
fetch_root handheld-ts handheld-seven /home/bazzite/chief-seven
fetch_root pclinux-ts pc-eight /home/bazzite/chief-eight
fetch_root handheld-ts handheld-nine /home/bazzite/chief-nine
fetch_root handheld-ts handheld-ten /home/bazzite/chief-ten
fetch_root pclinux-ts pc-nine /home/bazzite/chief-nine
fetch_root pclinux-ts pc-ten /home/bazzite/chief-ten

if [[ -z "$OKHOSTS" ]]; then
  log "chief block watch fetch inconclusive" '{}'
  silent "both chief hosts unreachable this poll" '{}'
  exit 0
fi

# First ever poll: establish the baseline only, never wake on history.
if [[ ! -f "$STATE" ]]; then
  if [[ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]]; then
    printf '%s' "$LIST" | sort -u > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"
  fi
  COUNT=$(printf '%s' "$LIST" | grep -c . || true)
  log "chief block watch baseline seeded" "{\"reports_seen\": $COUNT}"
  silent "baseline seeded, no wake on history" '{}'
  exit 0
fi

NEW=$(comm -13 <(sort -u "$STATE") <(printf '%s' "$LIST" | sort -u))
NEWCOUNT=$(printf '%s' "$NEW" | grep -c . || true)

# Refresh the baseline: keep lines from hosts that did not answer this
# poll, replace the rest with the fresh listing.
if [[ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]]; then
  {
    while IFS=$'\t' read -r h rest; do
      case " $OKHOSTS " in
        *" $h "*) ;;
        *) printf '%s\t%s\n' "$h" "$rest" ;;
      esac
    done < "$STATE"
    printf '%s' "$LIST"
  } | sort -u > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"
fi

if [[ "$NEWCOUNT" -gt 0 ]]; then
  NAMES=$(printf '%s' "$NEW" | head -n 20 | awk -F'\t' '{printf "%s %s\n", $1, $3}' | paste -sd'; ' -)
  PAYLOAD=$(jq -cn --arg names "$NAMES" --argjson count "$NEWCOUNT" '{new_or_changed_reports: $names, count: $count}')
  log "chief block watch: new CHIEF-REPORT" "$PAYLOAD"
  wake "New or changed CHIEF-REPORT in a chief dir" "$PAYLOAD"
else
  silent "no new chief reports" '{}'
fi
