#!/bin/bash
# Publish the VM lane-watcher as ONE coherent, atomic, monotonic snapshot on
# the handheld, at the same absolute paths the conveyor dispatcher is
# configured to read (the configured paths are symlinks into the current
# generation; a generation flip is a single symlink rename).
#
# Binding rules (Six's design read, relay 7085854500, adopted by Five):
# - Freshness binds to the ORIGIN's committed cycle (state.last_cycle) and the
#   exact state bytes OF THE STAGED COPY, never to copy time. (The origin is a
#   moving target: facts are computed from the staged generation itself, which
#   is always one complete committed origin state thanks to atomic saves.)
#   A snapshot demonstrably covers an event when the event's identity is
#   present in the snapshot's committed state; anything else reads as
#   unattributed downstream, never as a score.
# - One snapshot = source tree + state + watcher config + observer trusted
#   base, staged, verified (completeness, pins, import, internal consistency),
#   then published by a single rename of the `current` symlink. Never three
#   independent overwrites.
# - Monotonic: a staged generation whose origin last_cycle is OLDER than the
#   current generation's is refused (rollback); missing/partial files refuse.
# - The mirror manifest lives at the generation root, OUTSIDE the source tree
#   and state: mirror metadata is never watcher evidence.
# Usage: sync-mirror-to-handheld.sh [--loop]  (loop: publish check every 15s)
set -uo pipefail
if [ -z "${TUNNEL_PROXY:-}" ] && [ -n "${HTTPS_PROXY:-}" ]; then
  export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"
fi
SSH_CMD="ssh -F /home/hatch/.ssh/config"
REMOTE="handheld-ts"
MROOT="/home/hatch/lane-watcher-mirror"
PUBSTATE="/home/hatch/workspace/lane-watcher/mirror-publish-state.json"
ORIGIN_SRC="/home/hatch/workspace/lane-watcher"
ORIGIN_STATE="/home/hatch/.local/state/lane-watcher/state.json"
ORIGIN_TB="/home/hatch/workspace/goals/verification-upgrade/checklist-pilot/trusted-base"

exec 9>/tmp/lane-watcher-mirror-sync.lock
flock -n 9 || { echo "another mirror sync holds the lock" >&2; exit 1; }

publish_once() {
  # --- Origin sanity on the VM (the real observer and watcher live here) ---
  PYTHONDONTWRITEBYTECODE=1 python3 - "$ORIGIN_SRC" "$ORIGIN_STATE" "$ORIGIN_TB" <<'PY' || return 2
import hashlib, json, sys
from pathlib import Path
src, state_p, tb = map(Path, sys.argv[1:4])
try:
    state = json.loads(state_p.read_bytes())
    assert isinstance(state['last_cycle'], (int, float))
    config = json.loads((src / 'watcher-config.json').read_bytes())
    pins = config['grade_dispatch']['observer_pins']
    for name, pin in pins.items():
        assert hashlib.sha256((tb / name).read_bytes()).hexdigest() == pin, f'observer pin mismatch {name}'
    sys.path.insert(0, str(src))
    import grade_dispatcher, grade_host  # noqa: F401
    assert grade_dispatcher.TRIGGERS_ADMISSION_VERSION >= 1
    assert grade_host.TRIGGERS_ADMISSION_VERSION >= 1
except Exception as error:
    print(f'REFUSE origin check failed: {error}', file=sys.stderr)
    raise SystemExit(2)
PY

  local cur_seq=0 cur_cycle=0 cur_state="" cur_source=""
  if [ -f "$PUBSTATE" ]; then
    read -r cur_seq cur_cycle cur_state cur_source < <(python3 -c "
import json
d=json.load(open('$PUBSTATE'))
print(d['seq'], d['origin_last_cycle'], d['origin_state_sha256'], d['origin_source_sha256'])")
  fi
  local seq=$((cur_seq + 1))
  local gen
  gen=$(printf '%s/gen-%06d' "$MROOT" "$seq")

  # --- Stage the whole snapshot on the handheld ---
  $SSH_CMD "$REMOTE" "mkdir -p $gen/source $gen/state-dir $gen/trusted-base" || return 1
  rsync -az --delete --exclude '__pycache__/' -e "$SSH_CMD" "$ORIGIN_SRC/" "$REMOTE:$gen/source/" || return 1
  rsync -az -e "$SSH_CMD" "$ORIGIN_STATE" "$REMOTE:$gen/state-dir/state.json" || return 1
  rsync -az --delete -e "$SSH_CMD" "$ORIGIN_TB/" "$REMOTE:$gen/trusted-base/" || return 1

  # --- Verify the staged generation; facts come FROM the staged copy ---
  local facts
  facts=$($SSH_CMD "$REMOTE" "GEN=$gen python3 - <<'PY'
import hashlib, json, os, sys
from pathlib import Path
gen = Path(os.environ['GEN'])
try:
    raw = (gen / 'state-dir/state.json').read_bytes()
    state = json.loads(raw)
    last_cycle = state['last_cycle']
    assert isinstance(last_cycle, (int, float))
    config = json.loads((gen / 'source/watcher-config.json').read_bytes())
    pins = config['grade_dispatch']['observer_pins']
    for name, pin in pins.items():
        assert hashlib.sha256((gen / 'trusted-base' / name).read_bytes()).hexdigest() == pin, name
    manifest = []
    for path in sorted((gen / 'source').rglob('*')):
        if path.is_file() and '__pycache__' not in path.parts:
            manifest.append(f\"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(gen / 'source').as_posix()}\")
    sys.path.insert(0, str(gen / 'source'))
    import grade_dispatcher, grade_host  # noqa: F401
except Exception as error:
    print(f'REFUSE staged generation failed verification: {error}', file=sys.stderr)
    raise SystemExit(2)
print(f\"OK {last_cycle} {hashlib.sha256(raw).hexdigest()} {hashlib.sha256(chr(10).join(manifest).encode()).hexdigest()}\")
PY
") || { echo "$facts" >&2; $SSH_CMD "$REMOTE" "rm -rf $gen"; return 2; }
  local _ok last_cycle state_sha source_sha
  read -r _ok last_cycle state_sha source_sha <<<"$facts"

  # Monotonic origin progress: a rollback never publishes.
  if python3 -c "exit(0 if float('$last_cycle') < float('$cur_cycle') else 1)"; then
    echo "REFUSE origin rollback: staged last_cycle $last_cycle < published $cur_cycle" >&2
    $SSH_CMD "$REMOTE" "rm -rf $gen"
    return 2
  fi
  if [ "$state_sha" = "$cur_state" ] && [ "$source_sha" = "$cur_source" ]; then
    $SSH_CMD "$REMOTE" "rm -rf $gen"
    return 0  # already current; nothing to publish
  fi

  # --- Manifest (mirror metadata only; outside source and state) + flip ---
  local now_ts
  now_ts=$(date +%s)
  $SSH_CMD "$REMOTE" "cat > $gen/MIRROR-GENERATION.json" <<EOF
{"seq": $seq, "origin_last_cycle": $last_cycle, "origin_state_sha256": "$state_sha", "origin_source_sha256": "$source_sha", "published_at_unix": $now_ts, "note": "mirror metadata only; never watcher evidence"}
EOF
  $SSH_CMD "$REMOTE" "ln -s $gen $MROOT/current.tmp && mv -Tf $MROOT/current.tmp $MROOT/current" || return 1

  # Configured paths resolve into the current generation (idempotent).
  $SSH_CMD "$REMOTE" '
    link() { target="$1"; path="$2"; [ "$(readlink "$path" 2>/dev/null)" = "$target" ] && return 0; rm -rf "$path"; ln -s "$target" "$path"; }
    link ../lane-watcher-mirror/current/source /home/hatch/workspace/lane-watcher
    link ../../lane-watcher-mirror/current/state-dir /home/hatch/.local/state/lane-watcher
    mkdir -p /home/hatch/workspace/goals/verification-upgrade/checklist-pilot
    link ../../../../lane-watcher-mirror/current/trusted-base /home/hatch/workspace/goals/verification-upgrade/checklist-pilot/trusted-base
  ' || return 1

  # Prune all but the newest three generations.
  $SSH_CMD "$REMOTE" "ls -d $MROOT/gen-* 2>/dev/null | sort | head -n -3 | xargs -r rm -rf" || true

  python3 -c "
import json
json.dump({'seq': $seq, 'origin_last_cycle': $last_cycle, 'origin_state_sha256': '$state_sha', 'origin_source_sha256': '$source_sha'}, open('$PUBSTATE', 'w'), indent=1)"
  echo "published generation $seq (origin_last_cycle $last_cycle)"
}

if [ "${1:-}" = "--loop" ]; then
  while true; do
    publish_once || echo "$(date -Is) mirror publish refused/failed; current generation unchanged" >&2
    sleep 15
  done
else
  publish_once
fi
