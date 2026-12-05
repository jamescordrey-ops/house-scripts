#!/usr/bin/env bash
# cron-scripts-watch: failure hook for the converted cron scripts.
# Polls the status files under ~/.local/state/cron-scripts/ via the
# checker + dedupe evaluator. Silent while every converted job is
# healthy or its problem was already reported; wakes Five once per new
# failure/stale/missing signature. A problem that clears and recurs
# wakes again.
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"
OUT=$(DRY="${HATCH_HOOK_DRY_RUN:-0}" python3 "$HOME/workspace/cron-scripts/hook-eval.py") || {
    log 'cron-scripts hook-eval failed' '{}'
    silent 'hook evaluator error' '{}'
    exit 0
}
case "$OUT" in
    WAKE\ *) wake 'converted cron script problem' "${OUT#WAKE }" ;;
    *) silent 'no new converted cron script problems' '{}' ;;
esac
