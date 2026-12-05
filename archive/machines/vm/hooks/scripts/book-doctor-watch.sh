#!/usr/bin/env bash
set -uo pipefail
source "$HATCH_HOOK_RUNTIME"

OUT=$("$HOME/workspace/bin/pclinux-ts-ssh.sh" 'if [ -f ~/sara-lite-handoff/book-doctor/DONE.txt ]; then echo FOUND; head -c 1500 ~/sara-lite-handoff/book-doctor/DONE.txt; else echo ABSENT; fi' 2>/dev/null)
if [ $? -ne 0 ] || [ -z "$OUT" ]; then
  log "pc check inconclusive" '{}'
  silent "pc unreachable or no answer this poll" '{}'
  exit 0
fi

case "$OUT" in
  FOUND*)
    SUMMARY=$(printf '%s' "$OUT" | tail -n +2 | head -c 1200)
    log "book doctor DONE.txt found" '{}'
    disable_after_run
    wake "Book Doctor DONE.txt present on the PC" "$(printf '{"done_summary": %s}' "$(printf '%s' "$SUMMARY" | jq -Rs .)")"
    ;;
  *)
    silent "book doctor not finished yet" '{}'
    ;;
esac
