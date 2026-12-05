#!/usr/bin/env bash
# Focused harness for the wrapper-fix F1/F2 correction (grade
# GRADE-WRAPPER-FIX.md). Uses the REAL systemd-run and a stub driver
# that mimics codex-rc-job.sh startup: it creates its job folder at
# once, writes status.txt and exits 3 when the seat is "busy", and
# otherwise keeps running. Run on the handheld as bazzite.
set -u
WRAPPER="${1:-$HOME/house-scripts/scripts/chief-launch.sh}"
H=$(mktemp -d)
mkdir -p "$H/chief" "$H/sessions/2026/11/15" "$H/ctl" "$H/work"
cat > "$H/sessions/2026/11/15/rollout-test.jsonl" <<'JSON'
{"rate_limits":{"primary":{"used_percent":46.0}}}
JSON
TODAY=$(date +%F)
cat > "$H/chief/allowance-test.json" <<JSON
{"date":"$TODAY","day_start_used":43.0,"global_daily_cap":10.0,"max_concurrent":2,"points_sub_budget":3.0,"seats":[2,3],"written_by":"harness"}
JSON
echo "# stub brief" > "$H/brief.md"
cat > "$H/driver.sh" <<'EOS'
#!/usr/bin/env bash
SEAT="${CODEX_JOBROOT##*seat}"
JOB="$CODEX_JOBROOT/20990101-000000-000001"
mkdir -p "$JOB"
MODE=$(cat "/tmp/stubctl-$SEAT" 2>/dev/null || echo run)
if [ "$MODE" = busy ]; then
  echo "STATUS BUSY stub seat busy" > "$JOB/status.txt"
  exit 3
fi
if [ "$MODE" = die ]; then
  exit 0
fi
sleep 60
EOS
chmod +x "$H/driver.sh"
run_wrapper() {
  HOME="$H" CHIEF_HOME="$H/chief" CODEX_SESSIONS_DIR="$H/sessions" \
  CODEX_DRIVER="$H/driver.sh" \
    bash "$WRAPPER" --chief test --brief "$H/brief.md" --dir "$H/work" \
      --model gpt-6-luna --effort medium
}
PASS=0 FAIL=0
note() { if [ "$1" = 0 ]; then PASS=$((PASS+1)); echo "PASS: $2"; else FAIL=$((FAIL+1)); echo "FAIL: $2"; fi }
stop_units() { systemctl --user stop 'chief-test-*' 2>/dev/null; sleep 1; }

# Case A: seat 2 driver refuses (busy), seat 3 runs. Expect launch on
# seat 3, exit 0, both attempts on stderr (F1 + F2).
echo busy > /tmp/stubctl-2; echo run > /tmp/stubctl-3
OUT=$(run_wrapper 2>"$H/errA"); RC=$?
[ $RC -eq 0 ]; note $? "A exit 0"
echo "$OUT" | grep -q "seat=3"; note $? "A launched seat 3"
grep -q "failed on seat 2" "$H/errA"; note $? "A stderr names seat 2 failure"
grep -q "seat 3 (unit .* succeeded" "$H/errA"; note $? "A stderr names seat 3 success (F2)"
grep -q '"seat": 3' "$H/chief/launches.jsonl"; note $? "A launches.jsonl records seat 3"
stop_units

# Case B: both seats refuse. Expect exit 15 and both attempts logged.
echo busy > /tmp/stubctl-2; echo busy > /tmp/stubctl-3
rm -f "$H/chief/state-test.json"
OUT=$(run_wrapper 2>"$H/errB"); RC=$?
[ $RC -eq 15 ]; note $? "B exit 15"
grep -q "failed on seat 2" "$H/errB" && grep -q "failed on seat 3" "$H/errB"; note $? "B stderr names both failures"
stop_units

# Case C: first seat runs. Expect launch on seat 2 and a success line.
echo run > /tmp/stubctl-2; echo run > /tmp/stubctl-3
rm -f "$H/chief/state-test.json"
OUT=$(run_wrapper 2>"$H/errC"); RC=$?
[ $RC -eq 0 ]; note $? "C exit 0"
echo "$OUT" | grep -q "seat=2"; note $? "C launched seat 2"
grep -q "seat 2 (unit .* succeeded" "$H/errC"; note $? "C stderr names seat 2 success (F2)"
stop_units

# Case D: seat 2 driver dies mid-startup with no status.txt, seat 3
# runs. Expect failover to seat 3 (recheck F1 sub-case).
echo die > /tmp/stubctl-2; echo run > /tmp/stubctl-3
rm -f "$H/chief/state-test.json"
OUT=$(run_wrapper 2>"$H/errD"); RC=$?
[ $RC -eq 0 ]; note $? "D exit 0"
echo "$OUT" | grep -q "seat=3"; note $? "D launched seat 3 after silent death on seat 2"
grep -q "failed on seat 2" "$H/errD"; note $? "D stderr names seat 2 failure"
stop_units

# Case E: both seats die silently. Expect exit 15.
echo die > /tmp/stubctl-2; echo die > /tmp/stubctl-3
rm -f "$H/chief/state-test.json"
OUT=$(run_wrapper 2>"$H/errE"); RC=$?
[ $RC -eq 15 ]; note $? "E exit 15 when both drivers die silently"
stop_units

echo "harness: $PASS passed, $FAIL failed (sandbox $H)"
[ $FAIL -eq 0 ]
