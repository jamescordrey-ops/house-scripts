#!/usr/bin/env bash
# Run one Antigravity brief on the PC and publish a house doorbell status.
# Antigravity globals used: ~/.local/bin/agy, account sign-in under ~/.gemini
# (authentication only), and ~/agy-projects/GEMINI.md (staged as rules).
# The per-session rule supplies reads of the job's tree independently of
# settings.json permission fields (toolPermission, allowNonWorkspaceAccess,
# and trustedWorkspaces).
set -u
set -o pipefail

AGY="$HOME/.local/bin/agy"
PROJECTS="$HOME/agy-projects"
BRIEF=""
WORKSPACE="$PROJECTS"
JOBROOT="$HOME/agy-jobs"
TIMEOUT=1800
EFFORT=medium
MODEL=""

usage_error() {
  printf '%s\n' "$1" >&2
  printf '%s\n' 'Usage: agy-rc-job.sh --brief FILE [--workspace DIR] [--job-root DIR] [--timeout SECS] [--effort LEVEL] [--model NAME]' >&2
  exit 6
}

while (( $# )); do
  case "$1" in
    --brief|--workspace|--job-root|--timeout|--effort|--model)
      [[ -n ${2:-} && $2 != --* ]] || usage_error "Missing value for $1"
      ;;
    *) usage_error "Unknown argument: $1" ;;
  esac
  case "$1" in
    --brief) BRIEF=$2 ;;
    --workspace) WORKSPACE=$2 ;;
    --job-root) JOBROOT=$2 ;;
    --timeout) TIMEOUT=$2 ;;
    --effort) EFFORT=$2 ;;
    --model) MODEL=$2 ;;
  esac
  shift 2
done

[[ -f "$BRIEF" && -s "$BRIEF" ]] || usage_error '--brief must name a non-empty file'
[[ $TIMEOUT =~ ^[0-9]*[1-9][0-9]*$ ]] || usage_error '--timeout must be a positive whole number of seconds'
case "$EFFORT" in
  low|medium|high|xhigh|max) ;;
  *) usage_error '--effort must be low, medium, high, xhigh, or max' ;;
esac
# Keep the /home spelling used by the PC watcher for the default job root.
JOBROOT=$(realpath -ms -- "$JOBROOT") || exit 5
STAMP="$(date +%Y%m%d-%H%M%S)-$$"
JOB="$JOBROOT/$STAMP"
mkdir -p -- "$JOBROOT" && mkdir -- "$JOB" || exit 5
START=$SECONDS

finish() {
  local status=$1 rc=$2 reason=${3:-} line
  printf -v line 'STATUS %s job=%s model=%s effort=%s secs=%s rc=%s session=agy' \
    "$status" "$JOB" "${MODEL:-account-default}" "$EFFORT" "$((SECONDS - START))" "$rc"
  if [[ -n "$reason" ]]; then
    line+=" reason=$reason"
  fi
  # Publish the complete line in one rename so the watcher sees a final file.
  printf '%s\n' "$line" > "$JOB/.status.tmp" &&
    mv -- "$JOB/.status.tmp" "$JOB/status.txt" || exit 5
  printf '%s\n' "$line"
  if [[ $status == OK ]]; then
    exit 0
  fi
  # agy can exit successfully without producing the required result.
  if (( rc == 0 )); then
    exit 5
  fi
  exit "$rc"
}

read_usage() {
  timeout --kill-after=2s 20s "$AGY" -p '/usage'
}

parse_usage() {
  # agy print mode emits one tab-separated row per pool and limit.
  LC_ALL=C awk -F '\t' '
    BEGIN {
      keys[1] = "gemini_weekly_pct"
      keys[2] = "gemini_fivehour_pct"
      keys[3] = "claude_gpt_weekly_pct"
      keys[4] = "claude_gpt_fivehour_pct"
      pool["Gemini Models"] = 0
      pool["Claude and GPT models"] = 2
      limit["Weekly Limit Remaining"] = 1
      limit["Five Hour Limit Remaining"] = 2
    }
    /^[[:space:]]*$/ { next }
    $1 in pool && $2 in limit {
      index_for_row = pool[$1] + limit[$2]
      if (NF != 4 || $3 !~ /^(0|[1-9][0-9]?|100)%$/ || ++seen[index_for_row] != 1) {
        malformed = 1
      }
      percent[index_for_row] = $3 + 0
      next
    }
    NF > 1 || $1 in pool || /[[:space:]]Limit[[:space:]]+Remaining([[:space:]]|$)/ { malformed = 1 }
    END {
      if (malformed) exit 1
      for (i = 1; i <= 2; i++) if (seen[i] != 1) exit 1
      for (i = 1; i <= 4; i++) if (seen[i] == 1) printf "%s=%d\n", keys[i], percent[i]
    }
  ' "$1"
}

cp -- "$BRIEF" "$JOB/brief.md" &&
  cp -- "$PROJECTS/GEMINI.md" "$JOB/rules.md" || finish FAIL 5 staging-failed

if ! read_usage > "$JOB/usage-before.txt" 2>&1 ||
   ! parse_usage "$JOB/usage-before.txt" > "$JOB/usage.txt"; then
  finish FAIL 4 usage-unparsed
fi

case "${MODEL,,}" in
  '') guarded_pools=(gemini claude_gpt) ;;
  gemini|gemini[-[:space:]]*) guarded_pools=(gemini) ;;
  *) guarded_pools=(claude_gpt) ;;
esac
exhausted_pools=""
for pool in "${guarded_pools[@]}"; do
  if LC_ALL=C grep -qxE "${pool}_(weekly|fivehour)_pct=0" "$JOB/usage.txt"; then
    exhausted_pools+="${exhausted_pools:+,}$pool"
  fi
done
if [[ -n $exhausted_pools ]]; then
  finish FAIL 4 "quota-exhausted-credits-required pool=$exhausted_pools"
fi

# Compare physical paths so traversal and symlink targets cannot escape.
PHYSICAL_HOME=$(realpath -e -- "$HOME") || finish FAIL 6 scope-refused
WORKSPACE=$(realpath -e -- "$WORKSPACE") || finish FAIL 6 scope-refused
case "$WORKSPACE" in
  "$PHYSICAL_HOME/agy-projects"|"$PHYSICAL_HOME/agy-projects/"*) ;;
  *) finish FAIL 6 scope-refused ;;
esac
cd -P -- "$WORKSPACE" || finish FAIL 6 scope-refused

INBOX="$WORKSPACE/.agy-inbox-$STAMP"
mkdir -- "$INBOX" &&
  cp -- "$JOB/brief.md" "$JOB/rules.md" "$INBOX/" &&
  printf '%s\n' "$INBOX" > "$JOB/inbox.txt" || finish FAIL 5 staging-failed

PROMPT_FORMAT='Job: %s. Read the standing rules at %s/rules.md first and work under them. Read the full brief at %s/brief.md and carry it out exactly. The brief is the whole task; this message only points at it. Do not ask questions; if something blocks you, say so in your final response. When all work in the brief is complete, write your final response (summary only) to %s/result.txt as your last action.'
printf -v PROMPT "$PROMPT_FORMAT" "$STAMP" "$INBOX" "$INBOX" "$INBOX"
AGY_ARGS=(-p "$PROMPT" --remote-control --print-timeout "${TIMEOUT}s")
AGY_SETTINGS=$(jq -cn --arg rule "read_file($WORKSPACE/**)" \
  '{permissions:{allow:[$rule]}}') || finish FAIL 5 settings-encode-failed
AGY_ARGS+=(--settings "$AGY_SETTINGS")
# No named catalog model accepts --effort: effort-carrying slugs
# (-high/-medium/-low) conflict with it, orchestrator names skip it, and
# the Claude slugs reject it outright. So a named model never gets
# --effort; only the no-model default keeps the --effort pair.
if [[ -z "$MODEL" ]]; then
  AGY_ARGS+=(--effort "$EFFORT")
fi
if [[ -n "$MODEL" ]]; then
  AGY_ARGS+=(--model "$MODEL")
fi

timeout --kill-after=2s "${TIMEOUT}s" "$AGY" "${AGY_ARGS[@]}" > "$JOB/transcript.txt"
rc=$?
read_usage > "$JOB/usage-after.txt" 2>&1 || true

if [[ -f "$INBOX/result.txt" && ! -L "$INBOX/result.txt" && -s "$INBOX/result.txt" ]]; then
  cp -- "$INBOX/result.txt" "$JOB/result.txt" || finish FAIL 5 result-copy-failed
  finish OK 0
fi
finish FAIL "$rc" result-missing
