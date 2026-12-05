#!/usr/bin/env bash
# Shield fetcher cleanup sweep (ThinkCentre).
# Rules (James's proposed defaults, set 2026-11-08):
#   1. Delete fetched media older than 12 hours (James set 2026-11-09, was 36h, briefly 24h).
#   2. If the media folder still holds more than 150 GB, delete oldest
#      first until it is under the cap.
# An actively-downloading file (fetcher pid alive and the file is the
# current run's file) is never touched. --dry-run prints instead.
set -euo pipefail

BASE="/srv/shield-fetch"
MEDIA="$BASE/media"
LOG="$BASE/cleanup.log"
CAP_BYTES=$((150 * 1024 * 1024 * 1024))
AGE_MIN=$((12 * 60))
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1

stamp() { date "+%Y-%m-%d %H:%M:%S"; }

refuse_cleanup() {
  printf '%s cleanup skipped: %s\n' "$(stamp)" "$1" >&2
  exit 1
}

# When a fetcher is running, never guess which files it still needs.
LIVE_FILE=""
if [[ -f "$BASE/fetcher.pid" ]]; then
  pid="$(cat "$BASE/fetcher.pid")" || refuse_cleanup "cannot read fetcher PID"
  [[ "$pid" =~ ^[1-9][0-9]{0,9}$ ]] || refuse_cleanup "invalid fetcher PID"
  [[ "$pid" -le 2147483647 ]] || refuse_cleanup "invalid fetcher PID"
  if kill -0 "$pid" 2>/dev/null || [[ -d "/proc/$pid" ]]; then
    LIVE_FILE="$(python3 - "$BASE/state.json" "$pid" 2>/dev/null <<'PYTHON'
import json
import re
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    data = json.load(handle)
name = data.get("file")
if data.get("pid") != int(sys.argv[2]) or not isinstance(name, str):
    sys.exit(1)
if not re.fullmatch(r"[a-z0-9-]+\.(mkv|mp4|avi|ts)", name):
    sys.exit(1)
print(name)
PYTHON
)" || refuse_cleanup "active fetcher has no matching file state"
  fi
fi

is_live_file() {
  local name=${1##*/}
  [[ -n "$LIVE_FILE" && ( "$name" == "$LIVE_FILE" || "$name" == "$LIVE_FILE.tail" ) ]]
}

delete_one() {
  local f="$1"
  if [[ "$DRY_RUN" == "1" ]]; then
    echo "[dry-run] would delete $f"
  else
    rm -f "$f"
    echo "$(stamp) deleted $f" >> "$LOG"
  fi
}

[[ -d "$MEDIA" ]] || exit 0

# Rule 1: age.
while IFS= read -r -d '' f; do
  is_live_file "$f" && continue
  delete_one "$f"
done < <(find "$MEDIA" -type f -mmin +"$AGE_MIN" -print0)

# Rule 2: size cap, oldest first.
while true; do
  total="$(du -sb "$MEDIA" | cut -f1)"
  [[ "$total" -le "$CAP_BYTES" ]] && break
  oldest="$(find "$MEDIA" -type f -printf '%T@ %p\n' | sort -n | head -1 | cut -d' ' -f2-)"
  [[ -z "$oldest" ]] && break
  is_live_file "$oldest" && break
  delete_one "$oldest"
  [[ "$DRY_RUN" == "1" ]] && break
done

exit 0
