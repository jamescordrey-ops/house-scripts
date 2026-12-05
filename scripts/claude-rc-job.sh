#!/usr/bin/env bash
# claude-rc-job.sh: hand a brief to Claude Code on this PC as a live
# Remote Control session, so James can watch the run in the Claude app
# (headed mode). Machine: James's PC (run on the PC as user bazzite).
# It is the RC sibling of claude-job.sh with the same interface and exit
# codes. Differences: instead of print mode (-p), the run is an
# interactive Claude Code session started with --remote-control inside a
# tmux session, with --permission-mode bypassPermissions so it never
# stalls on a tool prompt. The pane scrollback is saved as
# transcript.txt (an interactive session has no event JSON).
# Brief and result exchange: the brief is staged inside the work dir at
# .claude-rc-<stamp>/brief.txt, a short opening prompt points Claude at
# it, and Claude writes its final response to
# .claude-rc-<stamp>/result.txt as its last action; this script copies
# it to the job folder. The staging folder is removed after a clean run
# and kept after a failed one, for diagnosis.
# Two mechanics proven in the 2026-11-11 manual proof run:
# 1. The opening prompt must be sent in two steps: the text literally,
#    a pause, then Enter on its own. Text and Enter in one send-keys
#    call leaves the prompt sitting unsubmitted in the input box.
# 2. A fresh work dir can open on the folder-trust prompt; the driver
#    answers it with Enter (the trust choice) for the job's own dir,
#    the same thing Five does by hand for Codex runs.
# Usage:
#   claude-rc-job.sh --brief BRIEF_FILE --dir WORK_DIR [--model MODEL]
#                    [--effort LEVEL] [--timeout SECONDS]
#   cat brief.txt | claude-rc-job.sh --dir WORK_DIR [...]
# Exit codes: 0 ok, 2 claude missing or signed out, 3 busy (another
# Claude job is running; the flock is shared with claude-job.sh),
# 4 usage limit, 5 the run failed or timed out, 6 bad arguments,
# 7 grade launch claim refused or unavailable.
# The tmux session is closed when the run ends; the session stays in
# the Claude app history. Model and effort are the caller's pick; the
# house rule (Fable at medium effort only) is Five's to apply.
# Added: 2026-11-11 by Five, at James's request ("run Claude headed").
# Dry run: pass --dry-run to print the steps without calling Claude.
set -u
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
TIMEOUT=1800
DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --brief|--dir|--model|--effort|--timeout)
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
case "$TIMEOUT" in
  ''|*[!0-9]*) echo "STATUS FAIL --timeout must be a whole number of seconds"; exit 6 ;;
esac

# Pre-trust the work dir: Claude's newer folder-trust dialog defaults
# to "No, exit", so answering it with Enter is no longer safe. Writing
# the trust entry into ~/.claude.json before launch is the reliable
# route; the transcript grep below stays as a fallback.
python3 - "$DIR" <<'PYEOF' 2>/dev/null || true
import json, os, sys
p = os.path.expanduser("~/.claude.json")
try:
    d = json.load(open(p))
except Exception:
    d = {}
_ap = sys.argv[1]
for _k in {_ap, _ap.replace("/home/bazzite", "/var/home/bazzite", 1), _ap.replace("/var/home/bazzite", "/home/bazzite", 1)}:
    d.setdefault("projects", {})[_k] = {"hasTrustDialogAccepted": True}
json.dump(d, open(p, "w"), indent=2)
PYEOF

JOBROOT="$HOME/claude-jobs"
mkdir -p "$JOBROOT"
IFS= read -r -d '' JOBROOT < <(realpath -ez -- "$JOBROOT") \
  || { echo "STATUS FAIL cannot resolve job root"; exit 5; }
STAMP="$(date +%Y%m%d-%H%M%S)-$$"
JOB="$JOBROOT/$STAMP"
record_path "$JOB" RECORDED_JOB
SESSION="claude-rc-$STAMP"
STAGE="$DIR/.claude-rc-$STAMP"
# Use the same grade destination and shared claim as the Codex driver.
# Dry runs check the claim without taking it.
if [ "$(basename "$(dirname "$DIR")")" = "grades" ] \
   && { [ -f "$DIR/GRADE-INPUTS.sha256" ] || [ -f "$DIR/grade-brief.md" ]; }; then
  GRADE_GUARD="$HOME/house-scripts/scripts/grade_launch_guard.py"
  if [ ! -f "$GRADE_GUARD" ]; then
    echo "STATUS FAIL grade launch guard missing: $GRADE_GUARD"
    exit 6
  fi
  if [ "$DRY" = 1 ]; then GRADE_GUARD_MODE=check; else GRADE_GUARD_MODE=claim; fi
  if ! GRADE_GUARD_OUT="$(python3 "$GRADE_GUARD" "$GRADE_GUARD_MODE" --dir "$DIR" --job "$JOB" --session "$SESSION" 2>&1)"; then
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
) </dev/null >/dev/null 2>&1 &
HEARTBEAT_PID=$!

echo "$SESSION" > "$JOB/tmux-session.txt"
record_path "$STAGE" RECORDED_STAGE
echo "$RECORDED_STAGE" > "$JOB/stage-dir.txt"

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

reached_usage_limit() {
  # Claude uses its error foreground for a blocking limit notice. Keep the
  # styled check on the visible pane so quoted text and old scrollback don't count.
  local sgr=$'\033\\['
  local error_fg='(31|91|38;5;(1|9|125|131|160|210|211)|38;2;(171;43;63|204;0;0|255;102;102|255;107;128))'
  local limit='((session|5-hour|weekly|Opus|Sonnet|Fable|usage|usage credit|monthly spend) )?limit'
  grep -qF "You've hit your " "$JOB/transcript.txt" 2>/dev/null &&
    tmux capture-pane -t "$SESSION" -p -e 2>/dev/null |
    grep -qE "^([[:blank:]]| |⎿|${sgr}[0-9;]*m)*${sgr}${error_fg}m([[:blank:]]| |⎿)*You've hit your ${limit}([[:blank:]]*·|\\.|${sgr}|$)"
}

close_session() {
  tmux kill-session -t "$SESSION" 2>/dev/null || true
}

# Preflight: Claude Code present and signed in, tmux present. Read-only.
if ! command -v claude >/dev/null 2>&1; then
  finish "NOCLAUDE" 2 0
fi
if ! claude auth status 2>/dev/null | grep -q '"loggedIn": *true'; then
  finish "NOAUTH" 2 0
fi
if ! command -v tmux >/dev/null 2>&1; then
  echo "STATUS FAIL tmux not found" | tee "$JOB/status.txt"
  echo "JOB $RECORDED_JOB"
  exit 2
fi

# The short opening prompt points Claude at the staged brief; the brief
# itself is never pasted into the terminal, so quoting and length are
# non-issues. The session name shown in the app is the brief's title.
TITLE_LINE="$(grep -m1 -v '^[[:space:]]*$' "$JOB/brief.txt" | sed 's/^#\{1,6\}[[:space:]]*//' | cut -c1-60)"
[ -z "$TITLE_LINE" ] && TITLE_LINE="Claude job $STAMP"
PROMPT_FORMAT='Job: %s. Read the full brief at %s/brief.txt and carry it out exactly. The brief is the whole task; this message only points at it. Do not ask questions; if something blocks you, say so in your final response. When all work in the brief is complete, write your final response (summary only) to %s/result.txt as your last action.'
printf -v INITIAL_PROMPT "$PROMPT_FORMAT" "$TITLE_LINE" "$STAGE" "$STAGE"
printf "$PROMPT_FORMAT\n" "$TITLE_LINE" "$RECORDED_STAGE" "$RECORDED_STAGE" > "$JOB/prompt.txt"
echo "$TITLE_LINE" > "$JOB/session-title.txt"

if [ "$DRY" = 1 ]; then
  echo "DRY: lock $JOBROOT/.lock (exclusive, non-blocking, shared with claude-job.sh)"
  echo "DRY: stage the brief at $STAGE/brief.txt"
  echo "DRY: tmux session $SESSION in $DIR running claude --remote-control \"$TITLE_LINE\" --permission-mode bypassPermissions"
  echo "DRY: send the opening prompt in two steps (text, pause, Enter); poll for $STAGE/result.txt plus an idle input box; transcript to $JOB/transcript.txt"
  finish "DRYRUN" 0 0
fi

# One Claude job at a time, shared lock with claude-job.sh.
exec 9>"$JOBROOT/.lock"
if ! flock -n 9; then
  finish "BUSY" 3 0
fi

# Stage the brief inside the work dir.
mkdir -p "$STAGE"
cp "$JOB/brief.txt" "$STAGE/brief.txt"

record_path "$DIR" RECORDED_DIR

# Generate the tmux runner so no nested quoting reaches the command.
# The runner records the TUI exit code and then holds the pane for a
# minute, so an instant TUI failure is captured instead of vanishing.
{
  echo '#!/usr/bin/env bash'
  echo 'export PATH="$HOME/.local/bin:$PATH"'
  printf 'cd -P -- %q || exit 1\n' "$RECORDED_DIR"
  printf 'claude --remote-control %q --permission-mode bypassPermissions' "$TITLE_LINE"
  if [ -n "$MODEL" ]; then
    printf ' --model %q' "$MODEL"
  fi
  if [ -n "$EFFORT" ]; then
    printf ' --effort %q' "$EFFORT"
  fi
  printf '\n'
  printf 'echo $? > %q\n' "$RECORDED_JOB/tui-exit.txt"
  echo 'sleep 60'
} > "$JOB/runner.sh"
chmod +x "$JOB/runner.sh"

START=$(date +%s)
# Make sure the dedicated lanes server is up first (no-op if running).
systemctl --user start tmux-lanes.service 2>/dev/null || true
if ! tmux new-session -d -s "$SESSION" -c "$DIR" "$JOB/runner.sh" 2> "$JOB/stderr.txt"; then
  finish "FAIL" 5 0
fi

# Wait for the TUI input box, clearing a folder-trust prompt if one
# appears, then send the opening prompt in the proven two steps.
SENT=0
TRUSTED=0
while [ "$SENT" = 0 ]; do
  sleep 2
  SECS=$(( $(date +%s) - START ))
  if [ -f "$JOB/tui-exit.txt" ]; then
    capture_transcript
    echo "STATUS FAIL TUI exited with code $(cat "$JOB/tui-exit.txt") before the prompt was sent" | tee -a "$JOB/stderr.txt"
    close_session
    finish "FAIL" 5 "$SECS"
  fi
  capture_transcript
  if [ "$TRUSTED" = 0 ] && grep -qi 'trust the files in this folder' "$JOB/transcript.txt" 2>/dev/null; then
    tmux send-keys -t "$SESSION" Enter
    TRUSTED=1
    sleep 2
    continue
  fi
  if grep -q 'remote-control is active' "$JOB/transcript.txt" 2>/dev/null; then
    tmux send-keys -t "$SESSION" -l "$INITIAL_PROMPT"
    sleep 1
    tmux send-keys -t "$SESSION" Enter
    SENT=1
    break
  fi
  if [ "$SECS" -ge 120 ]; then
    capture_transcript
    echo "STATUS FAIL TUI never reached a ready input box" | tee -a "$JOB/stderr.txt"
    close_session
    finish "FAIL" 5 "$SECS"
  fi
done

# Completion: the result file exists and the input box has sat idle
# (no working spinner) for two straight polls. A written result file
# with the TUI already gone also counts.
IDLE_POLLS=0
while :; do
  sleep 3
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
  if reached_usage_limit; then
    close_session
    finish "LIMIT" 4 "$SECS"
  fi
  if [ -s "$STAGE/result.txt" ]; then
    if grep -qE 'esc to interrupt|…\)' "$JOB/transcript.txt" 2>/dev/null; then
      IDLE_POLLS=0
    else
      IDLE_POLLS=$(( IDLE_POLLS + 1 ))
      if [ "$IDLE_POLLS" -ge 2 ]; then
        capture_transcript
        close_session
        finish "OK" 0 "$SECS"
      fi
    fi
  fi
  if [ "$SECS" -ge "$TIMEOUT" ]; then
    capture_transcript
    close_session
    finish "TIMEOUT" 5 "$SECS"
  fi
done
