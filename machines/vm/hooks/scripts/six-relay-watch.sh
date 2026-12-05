#!/usr/bin/env bash
set -uo pipefail
source "$HATCH_HOOK_RUNTIME"

STATE="$HOME/hooks/state/six-relay.state"
mkdir -p "$HOME/hooks/state"

LAST=0
if [[ -f "$STATE" ]]; then
  LAST=$(grep -E '^last_seen=' "$STATE" 2>/dev/null | tail -n 1 | cut -d= -f2)
  [[ "$LAST" =~ ^[0-9]+$ ]] || LAST=0
fi

# Fetch all PR #1 conversation comments via the PC's gh login (no credentials
# in this script). One compact JSON array: id, app slug, body.
# --paginate is load-bearing: without it the API returns only the first 30
# comments and every newer comment is invisible (this blinded the watcher
# once the thread passed 30 comments, 2026-11-16). --paginate prints one
# JSON array per page, so slurp and merge before projecting.
JSON=$("$HOME/workspace/bin/pclinux-ts-ssh.sh" 'gh api --paginate "repos/jamescordrey-ops/six-muse-relay/issues/1/comments?per_page=100"' 2>/dev/null | jq -sc 'add | [.[] | {id: .id, slug: (.performed_via_github_app.slug // ""), body: .body}]' 2>/dev/null)
if [[ -z "$JSON" || "$JSON" == "null" ]]; then
  log "six relay fetch inconclusive" '{}'
  silent "github unreachable or no answer this poll" '{}'
  exit 0
fi

MAXID=$(printf '%s' "$JSON" | jq -r 'map(.id) | max // 0')
NEW=$(printf '%s' "$JSON" | jq -c --argjson last "$LAST" '[.[] | select(.slug == "chatgpt-codex-connector" and .id > $last)]')
NEWCOUNT=$(printf '%s' "$NEW" | jq -r 'length')

# First ever poll: establish the baseline only, never wake on history.
if [[ "$LAST" -eq 0 ]]; then
  if [[ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]]; then
    printf 'last_seen=%s\n' "$MAXID" > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"
  fi
  log "six relay baseline seeded" "{\"max_id\": $MAXID}"
  silent "baseline seeded, no wake on history" '{}'
  exit 0
fi

if [[ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]]; then
  printf 'last_seen=%s\n' "$MAXID" > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"
fi

if [[ "$NEWCOUNT" -gt 0 ]]; then
  IDS=$(printf '%s' "$NEW" | jq -r 'map(.id | tostring) | join(",")')
  BODIES=$(printf '%s' "$NEW" | jq -r 'map(.body) | join("\n---\n")' | head -c 1500)
  PAYLOAD=$(jq -cn --arg ids "$IDS" --arg bodies "$BODIES" '{new_six_comment_ids: $ids, bodies: $bodies}')
  log "six relay new comment from Six" "{\"ids\": \"$IDS\"}"
  wake "New Six comment on six-muse-relay PR #1" "$PAYLOAD"
else
  silent "no new Six comments" '{}'
fi
