#!/usr/bin/env bash
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"
WATCH_DIR="${LANE_WATCH_DIR:-$HOME/workspace/lane-watcher}"
STATE_DIR="${LANE_WATCH_STATE:-$HOME/.local/state/lane-watcher}"
mkdir -p "$STATE_DIR"
exec 9>"$STATE_DIR/dispatch.lock"
flock -n 9 || exit 0
export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"

# Build-block scan (added 2026-11-22): the watcher records every build
# finish in state.json (grade_dispatch / fix_dispatch) but emits a
# judgment batch only for events it classifies as judgment calls. A
# build that ends BLOCKED emits no batch and surfaced only at the
# hourly sweep. lane-block-scan.py checks each newly observed build
# finish once (dedupe in ~/hooks/state/) and prints "WAKE <json>" when
# the finished job's result.txt first line is BLOCKED.
run_block_scan() {
  if [[ "${HATCH_HOOK_DRY_RUN:-0}" == 1 ]]; then
    DRY=1 python3 "$HOME/hooks/scripts/lane-block-scan.py" 2>/dev/null || echo SILENT
  else
    python3 "$HOME/hooks/scripts/lane-block-scan.py" 2>/dev/null || echo SILENT
  fi
}

# Grade-finish scan (added 2026-11-22): a finished grade writes
# GRADE-VERDICT.md into its staging dir under /home/bazzite/grades on
# the grade host, but nothing woke Five on it; the finish surfaced
# only through the round coordinator or the hourly sweep.
# lane-grade-scan.py checks each newly observed verdict file once
# (dedupe in ~/hooks/state/) and prints "WAKE <json>" carrying the
# package and verdict for every fresh grade finish.
run_grade_scan() {
  if [[ "${HATCH_HOOK_DRY_RUN:-0}" == 1 ]]; then
    DRY=1 python3 "$HOME/hooks/scripts/lane-grade-scan.py" 2>/dev/null || echo SILENT
  else
    python3 "$HOME/hooks/scripts/lane-grade-scan.py" 2>/dev/null || echo SILENT
  fi
}

if [[ "${HATCH_HOOK_DRY_RUN:-0}" == 1 ]]; then
  # dispatch.py prepare is never run on a dry run: its claims are
  # durable. When a fabricated fixture is staged under
  # ~/hooks/state/lane-block-fixture/ or lane-grade-fixture/, exercise
  # the matching scan against it instead (fixture state only, never
  # the real watcher state).
  BFIXTURE="$HOME/hooks/state/lane-block-fixture"
  GFIXTURE="$HOME/hooks/state/lane-grade-fixture"
  BPART=""
  GPART=""
  if [[ -d "$BFIXTURE" ]]; then
    SCAN=$(BLOCK_SCAN_LOCAL_ROOT="$BFIXTURE" python3 "$HOME/hooks/scripts/lane-block-scan.py" 2>/dev/null || echo SILENT)
    case "$SCAN" in
      WAKE\ *) BPART="${SCAN#WAKE }" ;;
    esac
  fi
  if [[ -d "$GFIXTURE" ]]; then
    SCAN=$(GRADE_SCAN_LOCAL_ROOT="$GFIXTURE" python3 "$HOME/hooks/scripts/lane-grade-scan.py" 2>/dev/null || echo SILENT)
    case "$SCAN" in
      WAKE\ *) GPART="${SCAN#WAKE }" ;;
    esac
  fi
  if [[ -n "$BPART" && -n "$GPART" ]]; then
    MERGED=$(printf '%s' "$BPART" | python3 -c 'import json,sys; b=json.load(sys.stdin); b.update(json.loads(sys.argv[1])); print(json.dumps(b))' "$GPART")
    wake 'Build blocked and grade finished (fixture dry-run proof)' "$MERGED"
  elif [[ -n "$BPART" ]]; then
    wake 'Build blocked (fixture dry-run proof)' "$BPART"
  elif [[ -n "$GPART" ]]; then
    wake 'Grade finished (fixture dry-run proof)' "$GPART"
  elif [[ -d "$BFIXTURE" || -d "$GFIXTURE" ]]; then
    silent 'lane dispatcher dry-run: fixture staged, no new fixture events' '{}'
  else
    silent 'lane dispatcher dry-run: no claims' '{}'
  fi
  exit 0
fi

SCAN=$(run_block_scan)
BLOCKS=""
case "$SCAN" in
  WAKE\ *) BLOCKS="${SCAN#WAKE }" ;;
esac

GSCAN=$(run_grade_scan)
GRADES=""
case "$GSCAN" in
  WAKE\ *) GRADES="${GSCAN#WAKE }" ;;
esac

PAYLOAD=$(python3 "$WATCH_DIR/dispatch.py" prepare --state-dir "$STATE_DIR")
if [[ -z "$PAYLOAD" && -z "$BLOCKS" && -z "$GRADES" ]]; then
  silent 'no lane judgment events' '{}'
  exit 0
fi
if [[ -z "$BLOCKS" && -z "$GRADES" ]]; then
  # Judgment batch only: the payload goes out unwrapped, as before.
  wake 'Lane judgment events: read event identities and watcher state' "$PAYLOAD"
  printf '%s' "$PAYLOAD" | python3 "$WATCH_DIR/dispatch.py" ack --state-dir "$STATE_DIR"
  exit 0
fi
MERGED="{}"
if [[ -n "$BLOCKS" ]]; then
  MERGED=$(printf '%s' "$BLOCKS" | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin)))')
fi
if [[ -n "$GRADES" ]]; then
  MERGED=$(printf '%s' "$MERGED" | python3 -c 'import json,sys; b=json.load(sys.stdin); b.update(json.loads(sys.argv[1])); print(json.dumps(b))' "$GRADES")
fi
if [[ -n "$PAYLOAD" ]]; then
  MERGED=$(printf '%s' "$MERGED" | python3 -c 'import json,sys; b=json.load(sys.stdin); b["lane_batch"]=json.loads(sys.argv[1]); print(json.dumps(b))' "$PAYLOAD")
fi
if [[ -n "$PAYLOAD" && -n "$BLOCKS" && -n "$GRADES" ]]; then
  wake 'Lane judgment events, build block(s), and grade finish(es): read event identities, watcher state, the blocked build results, and the grade verdicts' "$MERGED"
elif [[ -n "$PAYLOAD" && -n "$BLOCKS" ]]; then
  wake 'Lane judgment events and build block(s): read event identities, watcher state, and the blocked build results' "$MERGED"
elif [[ -n "$PAYLOAD" && -n "$GRADES" ]]; then
  wake 'Lane judgment events and grade finish(es): read event identities, watcher state, and the grade verdicts' "$MERGED"
elif [[ -n "$BLOCKS" && -n "$GRADES" ]]; then
  wake 'Build blocked and grade finished: read the blocked build results, the grade verdicts, and watcher state' "$MERGED"
elif [[ -n "$BLOCKS" ]]; then
  wake 'Build blocked: read the blocked build result and watcher state' "$MERGED"
elif [[ -n "$GRADES" ]]; then
  wake 'Grade finished: read the grade verdicts and watcher state' "$MERGED"
else
  wake 'Lane judgment events: read event identities and watcher state' "$MERGED"
fi
if [[ -n "$PAYLOAD" ]]; then
  printf '%s' "$PAYLOAD" | python3 "$WATCH_DIR/dispatch.py" ack --state-dir "$STATE_DIR"
fi
