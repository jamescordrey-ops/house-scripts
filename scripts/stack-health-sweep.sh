#!/usr/bin/env bash
# stack-health-sweep.sh: quick read-only health view of the whole stack. Changes nothing.
# Machine: James's PC or Five's VM (it reads the local stack map copy and spot-checks live ports).
# When to use: a fast "is everything up" answer without opening the full stack map.
# For the full picture read the stack map itself (stack-map.md next to the map script on the PC,
# or ~/workspace/stack-map/stack-map.md on the VM).
# Added: 2026-11-08 by Five (agent-improvement project).
# Dry run: this script is read-only, so --dry-run behaves the same as a normal run.
set -u
MAP=""
[ -f "$HOME/stack-map/stack-map.json" ] && MAP="$HOME/stack-map/stack-map.json"
[ -f "$HOME/workspace/stack-map/stack-map.json" ] && MAP="$HOME/workspace/stack-map/stack-map.json"
if [ -z "$MAP" ]; then
  echo "No stack map found on this box. Run stack-map.py on the PC first."
  exit 1
fi
rc=0
if ! python3 - "$MAP" <<'PYEOF'
import json, sys
with open(sys.argv[1]) as stream:
    d = json.load(stream)
print("Map from:", d["generated_at"])
for dev in d["devices"]:
    print("  %-28s %s" % (dev["name"][:28], dev["status"]))
if d["changes"]:
    print("Changes on that run:")
    for c in d["changes"]:
        print("  -", c)
PYEOF
then
  echo "Could not read the stack map." >&2
  rc=1
fi
check() {
  if curl -s -o /dev/null --max-time 4 "$1"; then
    echo "  OK   $2 ($1)"
  else
    echo "  FAIL $2 ($1)"
    rc=1
  fi
}
echo "Live spot checks:"
check http://192.168.1.10:8890/ "ThinkCentre dashboard"
check http://192.168.1.10:8401/ "FSSA MCP"
if curl -sk -o /dev/null --max-time 4 https://192.168.1.10:9090/; then
  echo "  OK   Handheld Cockpit"
else
  echo "  FAIL Handheld Cockpit"
  rc=1
fi
if ping -c1 -W1 192.168.1.10 >/dev/null 2>&1; then
  echo "  OK   Shield answers ping"
else
  echo "  FAIL Shield ping"
  rc=1
fi
exit "$rc"
