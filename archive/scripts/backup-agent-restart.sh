#!/usr/bin/env bash
# backup-agent-restart.sh: restart the dsh backup agent (altagent user service) and verify its web port.
# Machine: ThinkCentre (run on the ThinkCentre as user server or altagent).
# When to use: the backup agent dashboard will not open, or after changing its config or labels.
# The service is a USER service for altagent; a system-scope restart finds nothing. That is the gotcha.
# Added: 2026-11-08 by Five (agent-improvement project).
# Dry run: pass --dry-run to print every step without restarting anything.
set -u
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1
UIDA=$(id -u altagent)
runuser_cmd() {
  if [ "$(whoami)" = "altagent" ]; then
    env XDG_RUNTIME_DIR=/run/user/$UIDA DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$UIDA/bus systemctl --user "$@"
  else
    sudo -n runuser -u altagent -- env XDG_RUNTIME_DIR=/run/user/$UIDA DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$UIDA/bus systemctl --user "$@"
  fi
}
if [ "$DRY" = 1 ]; then
  echo "DRY: systemctl --user (altagent) restart backup-agent.service"
  echo "DRY: curl http://127.0.0.1:3080/ expecting HTTP 401 (401 means the agent is up)"
  exit 0
fi
runuser_cmd restart backup-agent.service
sleep 3
echo "backup-agent.service: $(runuser_cmd is-active backup-agent.service || true)"
code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 5 http://127.0.0.1:3080/ || echo 000)
echo "Web port 3080: HTTP $code (401 is the healthy answer)"
[ "$code" = "401" ] || { echo "Unexpected answer; check the service log."; exit 1; }
echo "Backup agent is up."
