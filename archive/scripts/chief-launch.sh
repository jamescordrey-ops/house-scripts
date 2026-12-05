#!/usr/bin/env bash
# chief-launch.sh: the ONLY launch path a machine coordinator (chief)
# may use to start a Codex worker job. Enforces, mechanically:
#   - a same-day allowance written by Five (seats owned, max
#     concurrent lanes, point sub-budget, global daily cap);
#   - the global daily pool cap, measured from the day's first
#     used_percent reading in the newest Codex session rollout;
#   - the chief's point sub-budget, with conservative attribution
#     (any pool rise while the chief's jobs ran counts against it);
#   - the chief's concurrency cap across its owned seats.
# A refusal is final for that launch; the chief reports it to Five.
#
# Usage:
#   chief-launch.sh --chief NAME --brief FILE --dir WORK_DIR
#                   [--model MODEL] [--effort LEVEL] [--sandbox MODE]
#                   [--dry-run]
#   chief-launch.sh --chief NAME --status
# --sandbox MODE passes through to the driver (a chief that must write
# its own state and launch workers runs with danger-full-access; the
# wake-router reaches that mode through its chief-launcher.sh shim).
# If the driver launch fails on the chosen seat, the next free seat is
# tried before refusing; launches.jsonl records the seat that launched.
# Exit codes: 0 launched (or status printed), 6 bad args,
#   10 global daily cap reached, 11 chief sub-budget reached,
#   12 concurrency full or no free seat, 13 allowance missing/stale
#   or incomplete, 14 pool reading or chief state unavailable,
#   15 driver launch failed.
# The allowance must carry day_start_used: the pool reading Five
# recorded at the day's start. The global cap is measured from it,
# never from the chief's first call of the day (grade F4).
# Env overrides (testing): CHIEF_HOME, CODEX_SESSIONS_DIR,
#   CODEX_DRIVER, CHIEF_TODAY.
set -u

CHIEF_HOME="${CHIEF_HOME:-$HOME/chief}"
SESSIONS_DIR="${CODEX_SESSIONS_DIR:-$HOME/.codex/sessions}"
DRIVER="${CODEX_DRIVER:-$HOME/house-scripts/scripts/codex-rc-job.sh}"
TODAY="${CHIEF_TODAY:-$(date +%F)}"
CHIEF="" BRIEF="" WORKDIR="" MODEL="gpt-6.2-sol" EFFORT="medium"
SANDBOX=""
DRY=0 STATUS=0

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

while [ $# -gt 0 ]; do
  case "$1" in
    --chief) CHIEF="$2"; shift 2;;
    --brief) BRIEF="$2"; shift 2;;
    --dir) WORKDIR="$2"; shift 2;;
    --model) MODEL="$2"; shift 2;;
    --effort) EFFORT="$2"; shift 2;;
    --sandbox) SANDBOX="$2"; shift 2;;
    --dry-run) DRY=1; shift;;
    --status) STATUS=1; shift;;
    *) echo "bad arg: $1" >&2; exit 6;;
  esac
done
[ -n "$CHIEF" ] || { echo "REFUSE: --chief required" >&2; exit 6; }

ALLOW="$CHIEF_HOME/allowance-$CHIEF.json"
STATE="$CHIEF_HOME/state-$CHIEF.json"
LOG="$CHIEF_HOME/launches.jsonl"
mkdir -p "$CHIEF_HOME"

read_pool() {
  python3 - "$SESSIONS_DIR" <<'PY'
import glob, json, os, sys
files = glob.glob(os.path.join(sys.argv[1], '**', '*.jsonl'),
                  recursive=True)
if not files:
    sys.exit(1)
newest = max(files, key=os.path.getmtime)
found = None
with open(newest, errors='replace') as fh:
    for line in fh:
        if 'used_percent' not in line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        def walk(o):
            global found
            if isinstance(o, dict):
                if 'used_percent' in o and isinstance(
                        o['used_percent'], (int, float)):
                    found = o['used_percent']
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(obj)
if found is None:
    sys.exit(1)
print(found)
PY
}

json_get() { python3 -c "import json,sys; d=json.load(open('$1')); print(d$2)"; }

if [ ! -f "$ALLOW" ]; then
  echo "REFUSE: no allowance file for chief $CHIEF" >&2; exit 13
fi
ALLOW_DATE=$(json_get "$ALLOW" "['date']")
if [ "$ALLOW_DATE" != "$TODAY" ]; then
  echo "REFUSE: allowance dated $ALLOW_DATE, today is $TODAY" >&2
  exit 13
fi

POOL=$(read_pool) || { echo "REFUSE: pool reading unavailable" >&2; exit 14; }

# The day's baseline comes from the allowance Five wrote (grade F4).
ALLOW_DAY_START=$(python3 -c "
import json, sys
d = json.load(open('$ALLOW'))
v = d.get('day_start_used')
sys.exit(1) if not isinstance(v, (int, float)) else print(v)") \
  || { echo "REFUSE: allowance has no day_start_used; Five must write it" >&2; exit 13; }

# Load or init state (grade F2/F3). A new day carries the running
# list over (the prune below drops finished units) and takes the
# baseline from the allowance. A pool reading below the baseline
# means the weekly reset landed mid-day: keep attributed and
# running, and re-baseline so the day's spend count survives.
python3 - "$STATE" "$TODAY" "$POOL" "$ALLOW_DAY_START" 2>/dev/null <<'PY' \
  || { echo "REFUSE: chief state unavailable (init)" >&2; exit 14; }
import json, os, sys
path, today = sys.argv[1], sys.argv[2]
pool, allow_start = float(sys.argv[3]), float(sys.argv[4])
st = {}
if os.path.exists(path):
    st = json.load(open(path))
running = st.get('running', [])
if st.get('day') != today:
    st = {'day': today, 'day_start_used': allow_start,
          'attributed': 0.0, 'last_reading': pool, 'running': running}
elif pool < float(st.get('day_start_used', pool)):
    spent_so_far = max(float(st.get('last_reading', pool))
                        - float(st['day_start_used']), 0.0)
    st['day_start_used'] = pool - spent_so_far
    st['last_reading'] = pool
for entry in st.setdefault('running', []):
    directory = entry.get('dir')
    # Historical relative paths have no saved launch cwd.
    if isinstance(directory, str) and os.path.isabs(directory):
        directory = os.path.realpath(directory)
        if directory == '/var/home' or directory.startswith('/var/home/'):
            directory = directory.removeprefix('/var')
        entry['dir'] = directory
json.dump(st, open(path, 'w'), indent=1)
PY
STATE_READ=$(python3 -c "
import json; st=json.load(open('$STATE'))
print(st['day_start_used'], st['attributed'])" 2>/dev/null) \
  || { echo "REFUSE: chief state unavailable (read)" >&2; exit 14; }
read DAY_START ATTRIBUTED <<< "$STATE_READ"

# Prune finished units; attribute pool movement while jobs ran.
RUNNING_JSON=$(python3 - "$STATE" "$POOL" <<'PY'
import json, subprocess, sys
path, pool = sys.argv[1], float(sys.argv[2])
st = json.load(open(path))
still = []
for entry in st['running']:
    active = subprocess.run(['systemctl', '--user', 'is-active',
                             entry['unit']], capture_output=True,
                            text=True).stdout.strip() == 'active'
    if active:
        still.append(entry)
if st['running'] and pool > st['last_reading']:
    st['attributed'] = round(st['attributed'] + pool - st['last_reading'], 3)
st['last_reading'] = pool
st['running'] = still
json.dump(st, open(path, 'w'), indent=1)
print(json.dumps(still))
PY
) || { echo "REFUSE: chief state unavailable (prune)" >&2; exit 14; }
RUNNING_COUNT=$(python3 -c "import json,sys; print(len(json.loads(sys.argv[1])))" "$RUNNING_JSON") \
  || { echo "REFUSE: chief state unavailable (count)" >&2; exit 14; }

if [ "$STATUS" = 1 ]; then
  echo "chief=$CHIEF pool_used_percent=$POOL day_start=$DAY_START attributed=$ATTRIBUTED running=$RUNNING_COUNT"
  python3 -c "
import json, sys
for e in json.loads(sys.argv[1]):
    print('running unit=%s seat=%s dir=%s' % (e['unit'], e['seat'], e['dir']))" "$RUNNING_JSON"
  exit 0
fi

[ -n "$BRIEF" ] && [ -n "$WORKDIR" ] || { echo "REFUSE: --brief and --dir required" >&2; exit 6; }
[ -f "$BRIEF" ] || { echo "REFUSE: brief not found: $BRIEF" >&2; exit 6; }

GLOBAL_CAP=$(json_get "$ALLOW" "['global_daily_cap']") \
  || { echo "REFUSE: allowance unreadable (global_daily_cap)" >&2; exit 13; }
SUB_BUDGET=$(json_get "$ALLOW" "['points_sub_budget']") \
  || { echo "REFUSE: allowance unreadable (points_sub_budget)" >&2; exit 13; }
MAX_CONC=$(json_get "$ALLOW" "['max_concurrent']") \
  || { echo "REFUSE: allowance unreadable (max_concurrent)" >&2; exit 13; }

GLOBAL_SPENT=$(python3 -c "print(round($POOL - $DAY_START, 3))") \
  || { echo "REFUSE: chief state unavailable (spend)" >&2; exit 14; }
python3 -c "exit(0 if $GLOBAL_SPENT < $GLOBAL_CAP else 1)" \
  || { echo "REFUSE: global daily cap reached (spent $GLOBAL_SPENT of $GLOBAL_CAP points)" >&2; exit 10; }
python3 -c "exit(0 if $ATTRIBUTED < $SUB_BUDGET else 1)" \
  || { echo "REFUSE: chief sub-budget reached (attributed $ATTRIBUTED of $SUB_BUDGET points)" >&2; exit 11; }
python3 -c "exit(0 if $RUNNING_COUNT < $MAX_CONC else 1)" \
  || { echo "REFUSE: concurrency full ($RUNNING_COUNT of $MAX_CONC lanes)" >&2; exit 12; }

FREE_SEATS=$(python3 - "$ALLOW" "$RUNNING_JSON" <<'PY'
import json, sys
allow = json.load(open(sys.argv[1]))
running = json.loads(sys.argv[2])
busy = {e['seat'] for e in running}
for seat in allow['seats']:
    if seat not in busy:
        print(seat)
PY
)
[ -n "$FREE_SEATS" ] || { echo "REFUSE: no free seat" >&2; exit 12; }

STAMP=$(date +%Y%m%d-%H%M%S)
if [ "$DRY" = 1 ]; then
  SEAT=$(echo "$FREE_SEATS" | head -1)
  UNIT="chief-$CHIEF-s$SEAT-$STAMP"
  echo "ALLOW chief=$CHIEF seat=$SEAT unit=$UNIT pool=$POOL global_spent=$GLOBAL_SPENT/$GLOBAL_CAP attributed=$ATTRIBUTED/$SUB_BUDGET running=$RUNNING_COUNT/$MAX_CONC model=$MODEL effort=$EFFORT sandbox=${SANDBOX:-default}"
  exit 0
fi

mkdir -p "$WORKDIR"
IFS= read -r -d '' WORKDIR < <(realpath -ez -- "$WORKDIR") \
  || { echo "REFUSE: cannot resolve work directory" >&2; exit 6; }
IFS= read -r -d '' BRIEF < <(realpath -ez -- "$BRIEF") \
  || { echo "REFUSE: cannot resolve brief path" >&2; exit 6; }
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$XDG_RUNTIME_DIR/bus}"
SANDBOX_ARGS=()
if [ -n "$SANDBOX" ]; then
  SANDBOX_ARGS=(--sandbox "$SANDBOX")
fi
# Seat failover: a driver launch that fails on one seat (for example a
# seat still tearing down its previous job) is tried on the next free
# seat before the launch is refused. Every attempt is logged to stderr;
# the state and launches.jsonl rows below record the seat that launched.
# systemd-run's exit code only proves the service was submitted, not
# that the driver started: the driver writes its job folder at once,
# and a startup refusal (busy seat lock, no auth) lands in that
# folder's status.txt within seconds, while a real start leaves the
# job running with no status.txt. Each attempt is verified against
# that evidence before it counts as launched (grade finding F1).
SEAT="" UNIT=""
for TRY_SEAT in $FREE_SEATS; do
  TRY_UNIT="chief-$CHIEF-s$TRY_SEAT-$STAMP"
  TRY_ROOT="$HOME/codex-jobs-seat$TRY_SEAT"
  mkdir -p "$TRY_ROOT"
  LAUNCH_EPOCH=$(date +%s)
  if ! systemd-run --user --collect --unit="$TRY_UNIT" \
        -E CODEX_JOBROOT="$TRY_ROOT" \
        -E XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" \
        -E DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \
        "$DRIVER" --brief "$BRIEF" --dir "$WORKDIR" \
        --model "$MODEL" --effort "$EFFORT" "${SANDBOX_ARGS[@]}" >/dev/null 2>&1; then
    echo "launch attempt failed on seat $TRY_SEAT (unit $TRY_UNIT): service submission refused" >&2
    continue
  fi
  STARTED=0 DRIVER_STATUS=""
  for _ in $(seq 1 25); do
    sleep 1
    NEWJOB=""
    for CAND in $(ls -td "$TRY_ROOT"/20* 2>/dev/null | head -3); do
      if [ "$(stat -c %Y "$CAND" 2>/dev/null || echo 0)" -ge $((LAUNCH_EPOCH - 2)) ]; then
        NEWJOB="$CAND"; break
      fi
    done
    if [ -n "$NEWJOB" ] && [ -f "$NEWJOB/status.txt" ]; then
      DRIVER_STATUS=$(head -1 "$NEWJOB/status.txt")
      break
    fi
    if [ -n "$NEWJOB" ]; then
      AGE=$(( $(date +%s) - $(stat -c %Y "$NEWJOB") ))
      if [ "$AGE" -ge 8 ]; then
        # An old-enough folder alone is not proof of a start: a driver
        # that died mid-startup without writing status.txt leaves the
        # same trace. The unit must still be active (recheck F1).
        if systemctl --user is-active --quiet "$TRY_UNIT"; then
          STARTED=1
        else
          DRIVER_STATUS="driver exited during startup (no status written)"
        fi
        break
      fi
    elif ! systemctl --user is-active --quiet "$TRY_UNIT" && [ $(( $(date +%s) - LAUNCH_EPOCH )) -ge 5 ]; then
      DRIVER_STATUS="no job folder created"
      break
    fi
  done
  if [ "$STARTED" != 1 ] && [ -z "$DRIVER_STATUS" ]; then
    if systemctl --user is-active --quiet "$TRY_UNIT"; then
      STARTED=1
    else
      DRIVER_STATUS="driver exited during startup"
    fi
  fi
  if [ "$STARTED" = 1 ]; then
    echo "launch attempt on seat $TRY_SEAT (unit $TRY_UNIT) succeeded" >&2
    SEAT="$TRY_SEAT" UNIT="$TRY_UNIT"
    break
  fi
  echo "launch attempt failed on seat $TRY_SEAT (unit $TRY_UNIT): driver startup refused: $DRIVER_STATUS" >&2
done
[ -n "$SEAT" ] || { echo "REFUSE: driver launch failed on every free seat" >&2; exit 15; }

record_path "$WORKDIR" RECORDED_DIR
record_path "$BRIEF" RECORDED_BRIEF
python3 - "$STATE" "$UNIT" "$SEAT" "$RECORDED_DIR" "$POOL" <<'PY'
import json, sys
path, unit, seat, workdir, pool = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], float(sys.argv[5])
st = json.load(open(path))
st['running'].append({'unit': unit, 'seat': seat, 'dir': workdir,
                      'reading_at_launch': pool})
json.dump(st, open(path, 'w'), indent=1)
PY
if [ $? -ne 0 ]; then
  echo "LAUNCHED chief=$CHIEF seat=$SEAT unit=$UNIT pool=$POOL (WARNING: state write failed; report to Five)" >&2
  exit 0
fi
python3 - "$LOG" "$CHIEF" "$UNIT" "$SEAT" "$MODEL" "$EFFORT" "$POOL" "$RECORDED_BRIEF" "$RECORDED_DIR" "$SANDBOX" <<'PY'
import json, sys, time
row = {'ts': time.time(), 'chief': sys.argv[2], 'unit': sys.argv[3],
       'seat': int(sys.argv[4]), 'model': sys.argv[5],
       'effort': sys.argv[6], 'pool_at_launch': float(sys.argv[7]),
       'brief': sys.argv[8], 'dir': sys.argv[9],
       'sandbox': sys.argv[10] or 'default'}
open(sys.argv[1], 'a').write(json.dumps(row) + '\n')
PY
echo "LAUNCHED chief=$CHIEF seat=$SEAT unit=$UNIT pool=$POOL"
exit 0
