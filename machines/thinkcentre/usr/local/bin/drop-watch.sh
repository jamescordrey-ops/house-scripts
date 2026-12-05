#!/usr/bin/env bash
# drop-watch.sh - report new relay-drop message files as JSON lines.
# Usage: drop-watch.sh EVENT_LOG [DROPS_DIR]
# Appends one JSON line per new DROPS_DIR/*.msg file to EVENT_LOG.
# Names already reported live in EVENT_LOG.state; a restart never
# re-reports them. Uses inotifywait when present, else polls every 2 s.
set -u
LOG=${1:?usage: drop-watch.sh EVENT_LOG [DROPS_DIR]}
DIR=${2:-/srv/archive/windmill-stack/relay-drop/drops}
STATE="$LOG.state"
NAME_RE='^[0-9]{8}T[0-9]{6}Z-[a-z0-9]{1,16}-[a-z0-9-]{1,32}\.msg$'
SUBJ_RE='^[^|]+ \| [^|]+ \| [^|]+ \| [^|]+$'

[ -d "$DIR" ] || { echo "drop-watch: no folder $DIR" >&2; exit 2; }
touch "$LOG" "$STATE" || exit 2

# One watcher per log; a second copy would double-report.
exec 9>"$STATE.lock"
flock -n 9 || { echo "drop-watch: already running for $LOG" >&2; exit 3; }

esc() { # JSON string body: drop control chars, escape \ and "
  printf '%s' "$1" | tr -d '\000-\037' | sed 's/\\/\\\\/g; s/"/\\"/g'
}

# Forget names no longer in DIR (acked or deleted). Names carry a
# timestamp, so a name that has left DIR never comes back.
prune() {
  LC_ALL=C comm -12 <(LC_ALL=C sort -u "$STATE") \
    <(cd "$DIR" && ls -1A | LC_ALL=C sort) >"$STATE.new" &&
    mv -f "$STATE.new" "$STATE"
}

scan() {
  local f name subj from ok bytes
  for f in "$DIR"/*.msg; do
    [ -f "$f" ] || continue
    name=${f##*/}
    grep -qxF -- "$name" "$STATE" && continue
    IFS= read -r subj <"$f" || true
    subj=${subj%$'\r'}
    bytes=$(wc -c <"$f")
    ok=false from=unknown
    if [[ $name =~ $NAME_RE ]]; then
      from=${name#*Z-}; from=${from%%-*}
      # Complete = subject has 4 fields and the file ends in a newline.
      [[ $subj =~ $SUBJ_RE ]] && [ -z "$(tail -c1 "$f")" ] && [ "$bytes" -gt 0 ] && ok=true
    fi
    # Log first, then state: a crash between the two repeats one
    # event (Five dedupes by file name) instead of losing it.
    printf '{"ts":"%s","event":"relay-drop","file":"%s","from":"%s","ok":%s,"bytes":%s,"subject":"%s"}\n' \
      "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(esc "$name")" "$from" "$ok" "$bytes" \
      "$(esc "${subj:0:200}")" >>"$LOG" || return 1
    printf '%s\n' "$name" >>"$STATE"
  done
}

prune
scan
if command -v inotifywait >/dev/null; then
  # 9>&- : children must not hold the lock after the watcher dies.
  exec 3< <(exec inotifywait -mq -e create,moved_to,close_write --format x "$DIR" 9>&-)
  IW=$!
  trap 'kill "$IW" 2>/dev/null' EXIT
  trap 'exit 0' TERM INT
  while :; do
    # Timed read: a rescan every 30 s covers any event missed at start.
    read -r -t 30 -u 3 _; rc=$?
    [ "$rc" -eq 1 ] && { echo "drop-watch: inotifywait ended; polling" >&2; break; }
    scan
  done
  kill "$IW" 2>/dev/null; trap - EXIT
fi
while :; do sleep 2 9>&-; scan; done
