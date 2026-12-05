#!/usr/bin/env bash
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"

LOG="$HOME/workspace/fssa-qa/crawl-ssa-2026-10-12/crawl.log"

if [[ ! -f "$LOG" ]]; then
  silent "crawl log not present yet" '{}'
  exit 0
fi

DONE_LINE="$(grep -E 'crawl done' "$LOG" | tail -1 || true)"
if [[ -n "$DONE_LINE" ]]; then
  disable_after_run
  wake "SSA crawl finished" "$(printf '{"summary": %s}' "$(printf '%s' "$DONE_LINE" | python3 -c 'import json,sys; print(json.dumps(sys.stdin.read().strip()))')")"
  exit 0
fi

if ! pgrep -f "crawl_ss[a].py" >/dev/null 2>&1; then
  LAST="$(tail -1 "$LOG" || true)"
  disable_after_run
  wake "SSA crawler process is gone but no completion line in the log (possible crash)" "$(printf '{"last_log_line": %s}' "$(printf '%s' "$LAST" | python3 -c 'import json,sys; print(json.dumps(sys.stdin.read().strip()))')")"
  exit 0
fi

PROG="$(grep -E 'progress|crawl start' "$LOG" | tail -1 || true)"
log "crawl still running" "$(printf '{"last": %s}' "$(printf '%s' "$PROG" | python3 -c 'import json,sys; print(json.dumps(sys.stdin.read().strip()))')")"
silent "crawl still running" '{}'
