#!/usr/bin/env bash
# audiobook-stack-restart.sh: restart the audiobook stack containers and check each web UI answers.
# Machine: ThinkCentre (run on the ThinkCentre as user server; compose runs without sudo).
# When to use: a stack service is stuck, missing books, or the stack was just updated.
# Added: 2026-11-08 by Five (agent-improvement project).
# Dry run: pass --dry-run to print every step without restarting anything.
set -eu
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1
STACK=/srv/archive/audiobook-stack
step() {
  if [ "$DRY" = 1 ]; then echo "DRY: $*"; else echo "+ $*"; "$@"; fi
}
if [ "$(hostname)" != "thinkcentre" ]; then
  echo "Run this on the ThinkCentre (ssh server@192.168.1.10)."; exit 1
fi
step docker compose -f "$STACK/docker-compose.yml" --project-directory "$STACK" restart
step docker compose -f "$STACK/docker-compose.yml" --project-directory "$STACK" ps
rc=0
for pair in "ReadMeABook 3030" "Prowlarr 9696" "qBittorrent 8080" "Jackett 9117" "Audiobookshelf 13378" "FlareSolverr 8191"; do
  name=${pair% *}; port=${pair#* }
  if [ "$DRY" = 1 ]; then echo "DRY: curl check $name on port $port"; continue; fi
  if ! code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 5 "http://127.0.0.1:$port/"); then
    code=000
    rc=1
  fi
  echo "$name ($port): HTTP $code"
done
if [ "$rc" = 0 ]; then
  echo "Done. Gluetun must show (healthy) in the ps output; if the VPN is down the stack stays dark on purpose."
fi
exit "$rc"
