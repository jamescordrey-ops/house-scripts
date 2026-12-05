#!/usr/bin/env bash
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"

# Watch Dana's two Gmail accounts for new mail from Passion to Care
# (the SFC agreement copy and/or direct deposit answer from the Oct 26 call).
# Script-only polling: no model tokens burn per poll. Wakes once, then disables.

STATE_DIR="$HOME/hooks/state"
SEEN="$STATE_DIR/dana-sfc-email-watch.seen"
mkdir -p "$STATE_DIR"
touch "$SEEN"

CLI=/opt/hatch/bin/hatch_gws_cli
QUERY='from:passiontocarehc.com newer:2026/10/25'

check_account() {
  local acct_id="$1" label="$2"
  local out
  if ! out="$("$CLI" gmail users messages list --account "$acct_id" --params "{\"userId\":\"me\",\"q\":\"$QUERY\",\"maxResults\":10}" 2>/dev/null)"; then
    log "gmail check failed" "{\"account\":\"$label\"}"
    return 0
  fi
  printf '%s' "$out" | SEEN_FILE="$SEEN" python3 -c '
import json, os, sys
seen = set()
try:
    with open(os.environ["SEEN_FILE"]) as f:
        seen = {line.strip() for line in f if line.strip()}
except OSError:
    pass
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
for m in d.get("messages", []):
    mid = m.get("id", "")
    if mid and mid not in seen:
        print(mid)
        break
'
}

hit_id=""
hit_acct=""
hit_id="$(check_account b0bfe12be02f42de85659412a96473c9 family-user || true)"
if [[ -n "$hit_id" ]]; then
  hit_acct="family-user"
else
  hit_id="$(check_account 2a1678439a9346bcaa0f2e100b01f79b family-user || true)"
  if [[ -n "$hit_id" ]]; then
    hit_acct="family-user"
  fi
fi

if [[ -n "$hit_id" ]]; then
  if [[ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]]; then
    echo "$hit_id" >> "$SEEN"
    disable_after_run
  fi
  wake "New email from Passion to Care in Dana's mailbox" "$(printf '{"message_id": "%s", "account": "%s"}' "$hit_id" "$hit_acct")"
  exit 0
fi

silent "no new Passion to Care email yet" '{}'
