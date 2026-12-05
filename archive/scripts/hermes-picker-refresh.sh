#!/usr/bin/env bash
# hermes-picker-refresh.sh: clear the Hermes models cache and restart the Hermes WebUI.
# Machine: handheld (run on the handheld as user bazzite; it steps into the hermes user with sudo).
# When to use: after ANY model picker change (labels, models, providers). Without the cache
# delete, the WebUI keeps serving the old picker. That is the gotcha this script exists for.
# Added: 2026-11-08 by Five (agent-improvement project).
# Dry run: pass --dry-run to print every step without changing anything.
set -u
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1
UIDH=$(id -u hermes)
CACHE=/var/home/hermes/.hermes/webui/models_cache.json
as_hermes() {
  sudo -n runuser -u hermes -- env XDG_RUNTIME_DIR=/run/user/$UIDH DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$UIDH/bus HOME=/var/home/hermes "$@"
}
if [ "$DRY" = 1 ]; then
  echo "DRY: rm -f $CACHE"
  echo "DRY: systemctl --user (hermes) restart hermes-webui.service"
  echo "DRY: curl http://127.0.0.1:8787/api/models and count the models"
  exit 0
fi
sudo -n rm -f "$CACHE"
as_hermes systemctl --user restart hermes-webui.service
sleep 3
echo "hermes-webui.service: $(as_hermes systemctl --user is-active hermes-webui.service || true)"
count=$(curl -s --max-time 8 http://127.0.0.1:8787/api/models | python3 -c "import sys,json; d=json.load(sys.stdin); print(len(d) if isinstance(d,list) else len(d.get('models',[])))" 2>/dev/null || echo "?")
echo "Picker now serves $count models."
echo "If the count is wrong, the two house patches in ~/hermes-webui (api/config.py and api/routes.py) may need reapplying after a WebUI update."
