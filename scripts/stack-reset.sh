#!/usr/bin/env bash
# stack-reset.sh: weekly reboot of the three computers, in order, with health checks.
# Machine: James's PC ONLY. HOSTING EXCEPTION: this script lives AND runs on the PC
# (~/stack-map/stack-reset.sh) because it reboots the ThinkCentre mid-sequence and
# cannot orchestrate from a box it is itself rebooting. Every other script in
# house-scripts/scripts is served from the ThinkCentre clone; this one is the exception.
# Order: ThinkCentre, then handheld, then the PC itself last.
# The Shield, eero, Hue Bridge, and Home Link dongle are NEVER rebooted by this script.
# Skip rules: if shield-cue.service is active on the ThinkCentre (a playlist is mid-run),
# the ThinkCentre reboot is skipped. If a Claude Code session or a Steam download is
# active on the PC, the PC reboot is skipped. Skips are logged, never forced.
# Results: log on the PC at ~/stack-map/reset-log.txt, a copy pushed to the ThinkCentre
# staging folder (Five pulls it to ~/workspace/stack-map/last-reset.md), and a fresh
# stack map run before the PC reboot. Five's stack-reset-verify cron checks the PC's
# own return on Sunday morning.
# Added: 2026-11-08 by Five (agent-improvement project).
# Dry run: pass --dry-run to print every step and run the skip checks without rebooting.
set -u
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1
TC=server@192.168.1.10
HH=bazzite@192.168.1.10
SSH="ssh -o BatchMode=yes -o ConnectTimeout=10"
LOG="$HOME/stack-map/reset-log.txt"
RESULTS=()
say() {
  if [ "$DRY" = 1 ]; then
    printf '%s\n' "$1"
  else
    printf '%s\n' "$1" | tee -a "$LOG"
  fi
}
note() { RESULTS+=("$1"); say "$1"; }
if [ "$DRY" = 0 ]; then
  mkdir -p "$HOME/stack-map" && : > "$LOG" || exit 1
fi
say "Stack reset run: $(date -Is) (dry-run=$DRY)"

wait_ssh() {
  local target=$1 tries=60
  for i in $(seq 1 $tries); do
    if $SSH "$target" true 2>/dev/null; then return 0; fi
    sleep 10
  done
  return 1
}

# ---- ThinkCentre ----
TC_SKIP=0
cue_rc=0
cue_state=$($SSH $TC 'systemctl is-active shield-cue.service' 2>/dev/null) || cue_rc=$?
case "$cue_rc:$cue_state" in
  0:active)
    TC_SKIP=1
    note "ThinkCentre: SKIPPED reboot (shield-cue.service active, playlist mid-run)."
    ;;
  3:inactive|3:failed) ;;
  *)
    TC_SKIP=1
    note "ThinkCentre: SKIPPED reboot (could not confirm shield-cue.service is stopped)."
    ;;
esac
if [ "$TC_SKIP" = 0 ]; then
  if [ "$DRY" = 1 ]; then
    note "ThinkCentre: DRY would reboot, wait for SSH, then verify docker containers, backup-agent.service, ports 8401 and 8890."
  else
    say "ThinkCentre: rebooting."
    $SSH $TC 'sudo -n reboot' 2>/dev/null || true
    sleep 15
    if wait_ssh $TC; then
      conts=$($SSH $TC "docker ps --format '{{.Names}}'" 2>/dev/null | sort | tr '\n' ' ')
      note "ThinkCentre: back up. Containers: $conts"
      for name in readmeabook audiobookshelf prowlarr qbittorrent gluetun; do
        case " $conts " in *" $name "*) ;; *) note "ThinkCentre: MISSING container $name";; esac
      done
      ba=$($SSH $TC 'U=$(id -u altagent); sudo -n runuser -u altagent -- env XDG_RUNTIME_DIR=/run/user/$U DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$U/bus systemctl --user is-active backup-agent.service' 2>/dev/null || echo unknown)
      note "ThinkCentre: backup-agent.service is $ba"
      curl -s -o /dev/null --max-time 5 http://192.168.1.10:8401/ && note "ThinkCentre: FSSA MCP 8401 answers." || note "ThinkCentre: FSSA MCP 8401 NOT answering."
      curl -s -o /dev/null --max-time 5 http://192.168.1.10:8890/ && note "ThinkCentre: dashboard 8890 answers." || note "ThinkCentre: dashboard 8890 NOT answering."
    else
      note "ThinkCentre: did NOT come back within 10 minutes."
    fi
  fi
fi

# ---- Handheld ----
if [ "$DRY" = 1 ]; then
  note "Handheld: DRY would reboot, wait for SSH, verify hermes-webui.service, and start the Cockpit container if it is down (it never auto-restarts)."
else
  say "Handheld: rebooting."
  $SSH $HH 'sudo -n reboot' 2>/dev/null || true
  sleep 15
  if wait_ssh $HH; then
    hw=$($SSH $HH 'U=$(id -u hermes); sudo -n runuser -u hermes -- env XDG_RUNTIME_DIR=/run/user/$U DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$U/bus systemctl --user is-active hermes-webui.service' 2>/dev/null || echo unknown)
    note "Handheld: back up. hermes-webui.service is $hw"
    if $SSH $HH "podman ps --format '{{.Names}}'" 2>/dev/null | grep -qx cockpit-ws; then
      note "Handheld: Cockpit container already running."
    else
      $SSH $HH 'podman start cockpit-ws' 2>/dev/null && note "Handheld: Cockpit container started by the reset script." || note "Handheld: Cockpit container could NOT be started."
    fi
    curl -sk -o /dev/null --max-time 5 https://192.168.1.10:9090/ && note "Handheld: Cockpit 9090 answers." || note "Handheld: Cockpit 9090 NOT answering."
  else
    note "Handheld: did NOT come back within 10 minutes."
  fi
fi

# ---- Report + fresh map (before the PC reboot) ----
if [ "$DRY" = 1 ]; then
  say "DRY: would push last-reset.md to the ThinkCentre staging folder and to this log."
  say "DRY: would run a fresh stack map (python3 ~/stack-map/stack-map.py)."
else
  {
    echo "# Stack reset result"
    echo ""
    echo "Run: $(date -Is)"
    echo ""
    for r in "${RESULTS[@]}"; do echo "- $r"; done
  } > "$HOME/stack-map/last-reset.md" || exit 1
  $SSH $TC 'mkdir -p ~/stack-map-stage/vm' 2>/dev/null || true
  scp -o BatchMode=yes -o ConnectTimeout=10 "$HOME/stack-map/last-reset.md" "$TC:~/stack-map-stage/vm/last-reset.md" 2>/dev/null || say "Push of last-reset.md to ThinkCentre staging failed."
  python3 "$HOME/stack-map/stack-map.py" >> "$LOG" 2>&1 || say "Fresh stack map run failed; see ~/stack-map/last-run.log."
fi

# ---- PC itself, last ----
PC_SKIP=0
if pgrep -fa '(^|/)claude( |$)' >/dev/null 2>&1 || pgrep -x claude >/dev/null 2>&1; then
  PC_SKIP=1
  note "PC: SKIPPED reboot (a Claude Code session is active)."
fi
if [ -d "$HOME/.local/share/Steam/steamapps/downloading" ] && [ -n "$(ls -A "$HOME/.local/share/Steam/steamapps/downloading" 2>/dev/null)" ]; then
  PC_SKIP=1
  note "PC: SKIPPED reboot (a Steam download is in progress)."
fi
if [ "$PC_SKIP" = 0 ]; then
  if [ "$DRY" = 1 ]; then
    note "PC: DRY would now reboot this PC as the last step."
  else
    note "PC: rebooting now (last step). Five's verify cron checks the return."
    cp "$LOG" "$HOME/stack-map/last-reset-log.txt" 2>/dev/null || true
    nohup sh -c 'sleep 3; systemctl reboot' >/dev/null 2>&1 &
  fi
fi
say "Stack reset run finished: $(date -Is)"
for r in "${RESULTS[@]}"; do echo "RESULT: $r"; done
