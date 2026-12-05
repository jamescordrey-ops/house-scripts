#!/usr/bin/env bash
# codex-job.sh: hand a brief to Codex CLI on this PC and collect the result.
# Machine: James's PC (run on the PC as user bazzite).
# When to use: an agent (Five, Hermes, dsh) delegates a coding job to OpenAI's
# Codex CLI without opening an interactive session. The calling agent SSHes
# to the PC and runs this script; Codex itself never leaves the PC. It is the
# Codex mirror of claude-job.sh, with the same interface and exit codes.
# Usage:
#   codex-job.sh --brief BRIEF_FILE --dir WORK_DIR [--model MODEL] [--effort LEVEL] [--sandbox MODE]
#   cat brief.txt | codex-job.sh --dir WORK_DIR [--model MODEL] [--effort LEVEL]
# It prints the job folder and a one-line STATUS line. The brief, raw Codex
# event output (JSONL), extracted result text, stderr, and status are all
# saved under ~/codex-jobs/<timestamp>/ on the PC.
# Exit codes: 0 ok, 2 codex missing or not signed in, 3 busy (another Codex
# job is running), 4 usage limit hit, 5 the Codex run failed, 6 bad arguments.
# Only ONE Codex job runs at a time (flock on ~/codex-jobs/.lock): Codex runs
# on James's ChatGPT Plus plan, one allowance pool shared with Hermes's GPT
# rows, so jobs are serialized on purpose. A job is capped at 30 minutes so
# the lock cannot be held forever.
# The script changes no Codex config: model and effort are passed per run.
# One deliberate difference from claude-job.sh: --sandbox defaults to
# workspace-write because "codex exec" defaults to read-only, which cannot do
# work; pass --sandbox danger-full-access or read-only to override.
# Added: 2026-11-08 by Five (Codex collab build, James's go).
# Dry run: pass --dry-run to print the steps without calling Codex.
set -u
# PATH fix (2026-11-13): launchers such as systemd-run user units start
# with a minimal PATH that lacks the user bin dirs, so the tool lookup
# below failed (NOCODEX) unless the caller passed the path in. Set the
# full path here, in the driver, so no caller has to.
export PATH="$HOME/.local/bin:$HOME/.local/node/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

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
DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --brief|--dir|--model|--effort|--sandbox)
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

JOBROOT="${CODEX_JOBROOT:-$HOME/codex-jobs}"
mkdir -p "$JOBROOT"
IFS= read -r -d '' JOBROOT < <(realpath -ez -- "$JOBROOT") \
  || { echo "STATUS FAIL cannot resolve job root"; exit 5; }
STAMP="$(date +%Y%m%d-%H%M%S)-$$"
JOB="$JOBROOT/$STAMP"
record_path "$JOB" RECORDED_JOB
mkdir -p "$JOB"
IFS= read -r -d '' JOB < <(realpath -ez -- "$JOB") \
  || { echo "STATUS FAIL cannot resolve job directory"; exit 5; }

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
  echo "STATUS $1 job=$RECORDED_JOB model=${MODEL:-default} effort=${EFFORT:-default} secs=${3:-0}" | tee "$JOB/status.txt"
  echo "JOB $RECORDED_JOB"
  exit "$2"
}

# Preflight: Codex present and signed in. Read-only, spends nothing.
if ! command -v codex >/dev/null 2>&1; then
  finish "NOCODEX" 2 0
fi
if ! codex login status >/dev/null 2>&1; then
  finish "NOAUTH" 2 0
fi

ARGS=(exec --json --skip-git-repo-check -s "$SANDBOX" -o "$JOB/result.txt")
[ -n "$MODEL" ] && ARGS+=(-m "$MODEL")
[ -n "$EFFORT" ] && ARGS+=(-c "model_reasoning_effort=$EFFORT")

if [ "$DRY" = 1 ]; then
  echo "DRY: lock $JOBROOT/.lock (exclusive, non-blocking)"
  echo "DRY: cd $DIR && timeout 1800 codex ${ARGS[*]} - < brief.txt > output.jsonl"
  echo "DRY: result text lands in result.txt via --output-last-message; status.txt written in $JOB"
  finish "DRYRUN" 0 0
fi

# One job at a time, whoever started it.
exec 9>"$JOBROOT/.lock"
if ! flock -n 9; then
  finish "BUSY" 3 0
fi

START=$(date +%s)
cd "$DIR" || finish "FAIL" 5 0
timeout 1800 codex "${ARGS[@]}" - < "$JOB/brief.txt" > "$JOB/output.jsonl" 2> "$JOB/stderr.txt"
RC=$?
SECS=$(( $(date +%s) - START ))

if [ "$RC" = 124 ]; then
  finish "TIMEOUT" 5 "$SECS"
fi
if [ "$RC" = 0 ] && [ -s "$JOB/result.txt" ]; then
  finish "OK" 0 "$SECS"
fi
# Limit check narrowed 2026-11-13: only Codex's own usage-limit banner
# wording counts, not words like "quota" in the job's own output, and a
# completed run (the OK check above) is never stamped LIMIT.
if grep -qiE 'hit your usage limit|reached your usage limit|usage limit.+try again' "$JOB/output.jsonl" "$JOB/stderr.txt" 2>/dev/null; then
  finish "LIMIT" 4 "$SECS"
fi
finish "FAIL" 5 "$SECS"
