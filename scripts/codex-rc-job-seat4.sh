#!/usr/bin/env bash
# codex-rc-job.sh: hand a brief to Codex CLI on this PC through the
# remote-control app-server daemon, so the run is a live session James can
# watch in Codex mobile (RC mode).
# Machine: James's PC (run on the PC as user bazzite).
# It is the RC sibling of codex-job.sh with the same interface and exit
# codes. Differences: the run is an interactive TUI session attached to the
# app-server daemon (codex --remote unix://<socket>) inside a tmux session,
# and the pane scrollback is saved as transcript.txt instead of an event
# JSONL (the TUI has no event stream).
# Brief and result exchange: --add-dir is not supported with --remote, so
# the brief is staged inside the work dir at .codex-rc-<stamp>/brief.txt
# (inside the sandbox root), Codex writes its final response to
# .codex-rc-<stamp>/result.txt as its last action, and this script copies
# it to the job folder. The staging folder is removed after a clean run
# and kept after a failed one, for diagnosis.
# Usage:
#   codex-rc-job.sh --brief BRIEF_FILE --dir WORK_DIR [--model MODEL]
#                   [--effort LEVEL] [--sandbox MODE] [--timeout SECONDS]
#   cat brief.txt | codex-rc-job.sh --dir WORK_DIR [...]
# Exit codes: 0 ok, 2 codex missing or signed out, 3 busy (another Codex
# job is running; the flock is shared with codex-job.sh), 4 usage limit,
# 5 the run failed or timed out, 6 bad arguments, 7 grade already
# claimed or running for this package (grade launch guard).
# The daemon is started with "codex remote-control start" when it is not
# already running. The tmux session is closed when the run ends; the
# thread stays in the app-server history for the phone app.
# Added: 2026-11-11 by Five, at James's request ("future runs in RC mode").
# Dry run: pass --dry-run to print the steps without calling Codex.
set -u
TRIGGERS_ADMISSION_VERSION=3
if [ "$#" -eq 1 ] && [ "$1" = "--triggers-admission-version" ]; then
  printf '%s\n' "$TRIGGERS_ADMISSION_VERSION"
  exit 0
fi
# PATH fix (2026-11-13): launchers such as systemd-run user units start
# with a minimal PATH that lacks the user bin dirs, so the tool lookup
# below failed (NOCODEX) unless the caller passed the path in. Set the
# full path here, in the driver, so no caller has to.
export PATH="$HOME/.local/bin:$HOME/.local/node/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

# Dedicated tmux server (fix, 2026-11-15): route every tmux call in
# this script to the "lanes" socket, whose server is owned by the
# always-on tmux-lanes.service user unit. The default tmux server was
# spawned inside whichever transient job unit ran tmux first and died
# when systemd cleaned that unit's cgroup up, killing unrelated jobs
# mid-run (proven 2026-11-15: recorder-grade-1.service teardown at
# 22:32:48 and chief-handheld-s2 teardown at 22:43:56 each killed the
# shared server and a running Claude grade with it).
tmux() { command tmux -L lanes "$@"; }

# Resolve against the physical filesystem before spelling the home alias.
# Allow missing paths for diagnostics and files that have yet to be written.
record_path() {
  local resolved
  IFS= read -r -d '' resolved < <(realpath -mz -- "$1") || return 1
  case "$resolved" in
    /var/home|/var/home/*) resolved="${resolved#/var}" ;;
  esac
  printf -v "$2" '%s' "$resolved"
}

BRIEF=""
DIR=""
MODEL=""
EFFORT=""
SANDBOX="workspace-write"
TIMEOUT=1800
DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --brief|--dir|--model|--effort|--sandbox|--timeout)
      if [ "$#" -lt 2 ]; then
        printf 'STATUS FAIL missing value for %s\n' "$1"
        exit 6
      fi
      ;;
  esac
  case "$1" in
    --brief) BRIEF="${2:-}"; shift 2 ;;
    --dir) DIR="${2:-}"; shift 2 ;;
    --model) MODEL="${2:-}"; shift 2 ;;
    --effort) EFFORT="${2:-}"; shift 2 ;;
    --sandbox) SANDBOX="${2:-}"; shift 2 ;;
    --timeout) TIMEOUT="${2:-}"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) echo "STATUS FAIL unknown argument: $1"; exit 6 ;;
  esac
done
if [ -z "$DIR" ] || [ ! -d "$DIR" ]; then
  echo "STATUS FAIL --dir must name an existing working directory"
  exit 6
fi
IFS= read -r -d '' DIR < <(realpath -ez -- "$DIR") \
  || { echo "STATUS FAIL cannot resolve working directory"; exit 6; }
case "$SANDBOX" in
  read-only|workspace-write|danger-full-access) ;;
  *) echo "STATUS FAIL --sandbox must be read-only, workspace-write, or danger-full-access"; exit 6 ;;
esac
case "$TIMEOUT" in
  ''|*[!0-9]*) echo "STATUS FAIL --timeout must be a whole number of seconds"; exit 6 ;;
esac

HAS_GRADE_INPUTS=0
if [ -e "$DIR/GRADE-INPUTS.sha256" ] || [ -L "$DIR/GRADE-INPUTS.sha256" ]; then
  HAS_GRADE_INPUTS=1
fi
# A leaked WINDMILL_DISPATCH_STAGE=build must not mask grade staging: a
# dispatch build carries a token; without one this is not a dispatch build,
# so clear the pointer and let the grade detection below see the staging.
if [ "$HAS_GRADE_INPUTS" = 1 ] && [ "${WINDMILL_DISPATCH_STAGE:-}" = build ] && [ -z "${WINDMILL_DISPATCH_TOKEN:-}" ]; then
  unset WINDMILL_DISPATCH_STAGE
fi

# Recognize grade staging independently of the enrollment pointer.
# The conveyor resolves the current attempt and decides admission.
if [ "${WINDMILL_DISPATCH_STAGE:-}" != build ] && { [ "$(basename "$(dirname "$DIR")")" = "grades" ] \
   || [ -e "$DIR/.conveyor-grade-brief.md" ] || [ -e "$DIR/grade-brief.md" ] \
   || [ -e "$DIR/GRADE-INPUTS.sha256" ] || [ -n "${WINDMILL_DISPATCH_TOKEN:-}" ] \
   || [ "${BRIEF##*/}" = "grade-brief.md" ] || [ "${BRIEF##*/}" = ".conveyor-grade-brief.md" ]; }; then
  if ! python3 - "$DIR" 4 "$TRIGGERS_ADMISSION_VERSION" "$DRY" "$BRIEF" \
      "$(dirname -- "${BASH_SOURCE[0]}")" <<'PY_ADMISSION'
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

directory, seat, version, dry_run, brief, scripts = sys.argv[1:]
sys.path.insert(0, scripts)
from grade_launch_guard import grade_destination_evidence
machine = {"bazzite-hh": "handheld", "bazzite-pc": "pc"}.get(socket.gethostname().split(".")[0])
if machine is None:
    sys.exit(1)

def canonical(path):
    return re.sub(r"^/var/home(?=/|$)", "/home", path)

try:
    cgroups = Path("/proc/self/cgroup").read_text().splitlines()
except OSError:
    cgroups = []
units = {row.rsplit("/", 1)[-1] for row in cgroups
         if "/" in row and row.rsplit("/", 1)[-1].endswith(".service")}
unit = units.pop() if len(units) == 1 else None
expected_unit = os.environ.get("WINDMILL_DISPATCH_UNIT")
if expected_unit and expected_unit != unit:
    sys.exit(1)

request = {
    "scope": "driver", "route": os.environ.get("WINDMILL_DISPATCH_ROUTE", "manual"),
    "machine": machine, "work_dir": canonical(directory), "seat": int(seat), "unit": unit,
    "token": os.environ.get("WINDMILL_DISPATCH_TOKEN"), "version": int(version),
    "dry_run": dry_run == "1",
}
request.update(grade_destination_evidence(directory, brief))
pointer = Path(directory) / "follow-on.json"
try:
    if pointer.is_file() and not pointer.is_symlink():
        payload = pointer.read_bytes()
        marker = json.loads(payload)
        if canonical(marker["grade_staging_dir"]) == request["work_dir"]:
            request["pointer"] = marker["package"]
            request["pointer_sha256"] = hashlib.sha256(payload).hexdigest()
except (OSError, ValueError, KeyError, TypeError, RecursionError):
    pass

try:
    reply = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
         "-o", "ConnectTimeout=10", "thinkcentre-ts",
         "python3 /srv/archive/windmill-stack/pilot/conveyor/source/conveyor/triggers_dispatch.py admission"],
        input=json.dumps(request), text=True, capture_output=True, timeout=20, check=True,
    )
    result = json.loads(reply.stdout)
    if (isinstance(result, dict) and result.get("allow") is True
            and type(result.get("enrolled")) is bool and type(result.get("mapped")) is bool
            and type(result.get("version")) is int and result["version"] >= int(version)
            and (not result["enrolled"] or result["mapped"] and "pointer" in request)):
        sys.exit(0)
except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
    pass
sys.exit(1)
PY_ADMISSION
  then
    echo "STATUS GRADECLAIMED conveyor admission refused or unavailable"
    exit 7
  fi
  unset WINDMILL_DISPATCH_TOKEN
else
  if [ -z "${WINDMILL_DISPATCH_TOKEN:-}" ]; then
    BUILD_LOCK_ROOT="$HOME/windmill-generalize/.conveyor"
    mkdir -p "$BUILD_LOCK_ROOT" && exec 8>>"$BUILD_LOCK_ROOT/build-manual-publication.lock" && flock -s 8 \
      || { echo "STATUS BUILDCLAIMED manual publication unavailable"; exit 7; }
  fi
  if [ "$HAS_GRADE_INPUTS" = 0 ] && [ "${CODEX_DIRECT_COMMISSION:-}" = "1" ]; then
    echo "DIRECT COMMISSION (Five-authorized, no conveyor record)"
    DIRECT_COMMISSION=1
  else
  BUILD_GUARD="$(dirname -- "${BASH_SOURCE[0]}")/grade_launch_guard.py"
  if ! python3 "$BUILD_GUARD" build-admission "$DIR" 4 "$TRIGGERS_ADMISSION_VERSION" "$DRY"; then
    echo "STATUS BUILDCLAIMED conveyor admission refused or unavailable"
    exit 7
  fi
  fi
  unset WINDMILL_DISPATCH_TOKEN WINDMILL_DISPATCH_ATTEMPT
fi

JOBROOT="$HOME/codex-jobs-seat4"
mkdir -p "$JOBROOT"
IFS= read -r -d '' JOBROOT < <(realpath -ez -- "$JOBROOT") \
  || { echo "STATUS FAIL cannot resolve job root"; exit 5; }
STAMP="$(date +%Y%m%d-%H%M%S)-$$"
JOB="$JOBROOT/$STAMP"
record_path "$JOB" RECORDED_JOB
SESSION="codex-rc-$STAMP"
STAGE="$DIR/.codex-rc-$STAMP"
# Grade launch guard (grade-launch-guard-1, 2026-11-18): a
# grade staging dir (an immediate child of a grades root,
# holding GRADE-INPUTS.sha256 or grade-brief.md) may host
# only one live grade across all seats. The per-seat lock
# below cannot see other seats, and two launchers graded
# one package at once on 2026-11-18. The guard records an
# atomic launch claim and refuses when a grade for the
# same package is already claimed or running. Dry runs
# check without claiming.
if [ "$(basename "$(dirname "$DIR")")" = "grades" ] \
   && { [ -f "$DIR/GRADE-INPUTS.sha256" ] || [ -f "$DIR/grade-brief.md" ]; }; then
  GRADE_GUARD="$HOME/house-scripts/scripts/grade_launch_guard.py"
  if [ ! -f "$GRADE_GUARD" ]; then
    echo "STATUS FAIL grade launch guard missing: $GRADE_GUARD"
    exit 6
  fi
  if [ "$DRY" = 1 ]; then GRADE_GUARD_MODE=check; else GRADE_GUARD_MODE=claim; fi
  GRADE_GUARD_OUT="$(python3 "$GRADE_GUARD" "$GRADE_GUARD_MODE" --dir "$DIR" --job "$JOB" --session "$SESSION" 2>&1)"
  GRADE_GUARD_RC=$?
  if [ $GRADE_GUARD_RC -ne 0 ]; then
    echo "STATUS GRADECLAIMED $GRADE_GUARD_OUT"
    exit 7
  fi
fi
mkdir -p "$JOB"
IFS= read -r -d '' JOB < <(realpath -ez -- "$JOB") \
  || { echo "STATUS FAIL cannot resolve job directory"; exit 5; }

# Keep the job's heartbeat separate from its staged brief.
HEARTBEAT_PID=""
stop_heartbeat() {
  if [ -n "${HEARTBEAT_PID:-}" ]; then
    kill "$HEARTBEAT_PID" 2>/dev/null || true
    wait "$HEARTBEAT_PID" 2>/dev/null || true
  fi
}
trap stop_heartbeat EXIT
(
  # Wait in Bash so cleanup can interrupt and reap the current sleep.
  trap 'if [ -n "${!:-}" ]; then kill "$!" 2>/dev/null; wait "$!" 2>/dev/null; fi; exit 0' TERM
  while kill -0 "$$" 2>/dev/null; do
    touch "$JOB/heartbeat" 2>/dev/null || exit 0
    sleep 30 &
    wait "$!"
  done
) </dev/null >/dev/null 2>&1 8>&- &
HEARTBEAT_PID=$!

echo "$SESSION" > "$JOB/tmux-session.txt"
record_path "$STAGE" RECORDED_STAGE
echo "$RECORDED_STAGE" > "$JOB/stage-dir.txt" || exit 5
if [ "${DIRECT_COMMISSION:-}" = "1" ]; then
  echo "DIRECT COMMISSION (Five-authorized, no conveyor record)" > "$JOB/direct-commission.txt"
fi
exec 8>&-

# Save the brief into the job folder either way, so the log is self-contained.
if [ -n "$BRIEF" ]; then
  if [ ! -f "$BRIEF" ]; then
    record_path "$BRIEF" RECORDED_BRIEF
    echo "STATUS FAIL brief file not found: $RECORDED_BRIEF" | tee "$JOB/status.txt"
    echo "JOB $RECORDED_JOB"
    exit 6
  fi
  cp "$BRIEF" "$JOB/brief.txt"
elif [ ! -t 0 ]; then
  cat > "$JOB/brief.txt"
else
  echo "STATUS FAIL no brief given (use --brief FILE or pipe the brief on stdin)" | tee "$JOB/status.txt"
  echo "JOB $RECORDED_JOB"
  exit 6
fi
if [ ! -s "$JOB/brief.txt" ]; then
  echo "STATUS FAIL brief is empty" | tee "$JOB/status.txt"
  echo "JOB $RECORDED_JOB"
  exit 6
fi

finish() {
  # $1 = status word, $2 = exit code, $3 = seconds elapsed
  if [ -s "$STAGE/result.txt" ]; then
    cp "$STAGE/result.txt" "$JOB/result.txt"
  fi
  if [ "$1" = "OK" ]; then
    rm -rf "$STAGE"
  fi
  echo "STATUS $1 job=$RECORDED_JOB model=${MODEL:-default} effort=${EFFORT:-default} secs=${3:-0} rc=1 session=$SESSION" | tee "$JOB/status.txt"
  echo "JOB $RECORDED_JOB"
  exit "$2"
}

capture_transcript() {
  tmux capture-pane -t "$SESSION" -p -S -10000 > "$JOB/transcript.txt" 2>/dev/null || true
}

close_session() {
  tmux kill-session -t "$SESSION" 2>/dev/null || true
}

# Preflight: Codex present and signed in, tmux present. Read-only.
if ! command -v codex >/dev/null 2>&1; then
  finish "NOCODEX" 2 0
fi
if ! codex login status >/dev/null 2>&1; then
  finish "NOAUTH" 2 0
fi
if ! command -v tmux >/dev/null 2>&1; then
  echo "STATUS FAIL tmux not found" | tee "$JOB/status.txt"
  echo "JOB $RECORDED_JOB"
  exit 2
fi

# The short opening prompt points Codex at the staged brief; the brief
# itself is never pasted into the terminal, so quoting and length are
# non-issues.
TITLE_LINE="$(grep -m1 -v '^[[:space:]]*$' "$JOB/brief.txt" | sed 's/^#\{1,6\}[[:space:]]*//' | cut -c1-80)"
PROMPT_FORMAT='Job: %s. Read the full brief at %s/brief.txt and carry it out exactly. The brief is the whole task; this message only points at it. Do not ask questions; if something blocks you, say so in your final response. When all work in the brief is complete, write your final response (summary only) to %s/result.txt as your last action.'
printf -v INITIAL_PROMPT "$PROMPT_FORMAT" "$TITLE_LINE" "$STAGE" "$STAGE"
printf "$PROMPT_FORMAT\n" "$TITLE_LINE" "$RECORDED_STAGE" "$RECORDED_STAGE" > "$JOB/prompt.txt"

if [ "$DRY" = 1 ]; then
  echo "DRY: ensure the remote-control daemon (codex remote-control start if down)"
  echo "DRY: lock $JOBROOT/.lock (exclusive, non-blocking, shared with codex-job.sh)"
  echo "DRY: stage the brief at $STAGE/brief.txt"
  echo "DRY: tmux session $SESSION in $DIR running codex --remote unix://<daemon socket>"
  echo "DRY: poll for $STAGE/result.txt plus the TUI Worked-for line; transcript to $JOB/transcript.txt"
  finish "DRYRUN" 0 0
fi

# Make sure the remote-control daemon is up, and learn its socket path.
VERSION_JSON="$(codex app-server daemon version 2>/dev/null || true)"
if ! printf '%s' "$VERSION_JSON" | grep -q '"status":"running"'; then
  codex remote-control start > "$JOB/daemon-start.txt" 2>&1 || finish "FAIL" 5 0
  VERSION_JSON="$(codex app-server daemon version 2>/dev/null || true)"
fi
# Keep the daemon response intact apart from its two recorded paths.
printf '%s' "$VERSION_JSON" | python3 -c '
import json, os, sys
raw = sys.stdin.read()
try:
    version = json.loads(raw)
except ValueError:
    sys.stdout.write(raw)
    sys.exit(0)
changed = False
if isinstance(version, dict):
    for field in ("managedCodexPath", "socketPath"):
        path = version.get(field)
        if isinstance(path, str) and path:
            resolved = os.path.realpath(path)
            if resolved == "/var/home" or resolved.startswith("/var/home/"):
                resolved = resolved.removeprefix("/var")
            if resolved != path:
                version[field] = resolved
                changed = True
sys.stdout.write(json.dumps(version) if changed else raw)
' > "$JOB/daemon-version.json"
SOCKET=""
IFS= read -r -d '' SOCKET < <(printf '%s' "$VERSION_JSON" | python3 -c '
import json, sys
path = json.load(sys.stdin).get("socketPath")
if isinstance(path, str):
    sys.stdout.write(path + chr(0))
' 2>/dev/null) || true
if [ -z "$SOCKET" ] || [ ! -S "$SOCKET" ]; then
  echo "STATUS FAIL app-server daemon socket not found" | tee "$JOB/stderr.txt"
  finish "FAIL" 5 0
fi

# One Codex job at a time, shared lock with codex-job.sh.
exec 9>"$JOBROOT/.lock"
if ! flock -n 9; then
  finish "BUSY" 3 0
fi

# Stage the brief inside the work dir, the one root the remote TUI and
# its sandbox are guaranteed to share.
mkdir -p "$STAGE"
cp "$JOB/brief.txt" "$STAGE/brief.txt"

record_path "$DIR" RECORDED_DIR

# Verify the socket target before choosing the address to hand to Codex.
IFS= read -r -d '' CONNECT_SOCKET < <(realpath -ez -- "$SOCKET") || finish "FAIL" 5 0
# The daemon advertises a stable control address, which can be a symlink.
# Preserve that endpoint spelling if it is absolute and has no dot components.
case "$SOCKET/" in
  */./*|*/../*) ;;
  /*) CONNECT_SOCKET="$SOCKET" ;;
esac

# Generate the tmux runner so no nested quoting reaches the TUI command.
# The runner records the TUI exit code and then holds the pane for a
# minute, so an instant TUI failure is captured instead of vanishing.
{
  echo '#!/usr/bin/env bash'
  echo 'export PATH="$HOME/.local/bin:$PATH"'
  printf 'cd -P -- %q || exit 1\n' "$RECORDED_DIR"
  # Codex checks folder trust against the physical workspace spelling.
  printf 'codex --remote "$1" --no-alt-screen -C "$PWD" -s %q -a never' "$SANDBOX"
  if [ -n "$MODEL" ]; then
    printf ' -m %q' "$MODEL"
  fi
  if [ -n "$EFFORT" ]; then
    printf ' -c %q' "model_reasoning_effort=$EFFORT"
  fi
  printf ' "$2"\n'
  printf 'echo $? > %q\n' "$RECORDED_JOB/tui-exit.txt"
  echo 'sleep 60'
} > "$JOB/runner.sh"
chmod +x "$JOB/runner.sh"

START=$(date +%s)
# Make sure the dedicated lanes server is up first (no-op if running).
systemctl --user start tmux-lanes.service 2>/dev/null || true
if ! tmux new-session -d -s "$SESSION" -c "$DIR" "$JOB/runner.sh" "unix://$CONNECT_SOCKET" "$INITIAL_PROMPT" 2> "$JOB/stderr.txt"; then
  finish "FAIL" 5 0
fi

while :; do
  sleep 2
  SECS=$(( $(date +%s) - START ))
  if [ -f "$JOB/tui-exit.txt" ]; then
    capture_transcript
    if [ -s "$STAGE/result.txt" ]; then
      close_session
      finish "OK" 0 "$SECS"
    fi
    echo "STATUS FAIL TUI exited with code $(cat "$JOB/tui-exit.txt")" | tee -a "$JOB/stderr.txt"
    close_session
    finish "FAIL" 5 "$SECS"
  fi
  if ! tmux has-session -t "$SESSION" 2>/dev/null; then
    if [ -s "$STAGE/result.txt" ]; then
      finish "OK" 0 "$SECS"
    fi
    finish "FAIL" 5 "$SECS"
  fi
  capture_transcript
  if [ -s "$STAGE/result.txt" ] && grep -q 'Worked for' "$JOB/transcript.txt" 2>/dev/null; then
    capture_transcript
    close_session
    finish "OK" 0 "$SECS"
  fi
  # Limit check narrowed 2026-11-13: the old pattern matched any screen
  # text containing "quota" or "rate limit", including the job's own
  # material, and killed healthy runs (seat 3 timing audit). Only the
  # tail of the pane counts, where the TUI prints its own banner, and
  # only Codex's banner wording. The OK check above runs first, so a
  # finished run is never stamped LIMIT.
  if tail -n 20 "$JOB/transcript.txt" 2>/dev/null | grep -qiE 'hit your usage limit|reached your usage limit|usage limit.+try again'; then
    close_session
    finish "LIMIT" 4 "$SECS"
  fi
  if [ "$SECS" -ge "$TIMEOUT" ]; then
    capture_transcript
    close_session
    finish "TIMEOUT" 5 "$SECS"
  fi
done
