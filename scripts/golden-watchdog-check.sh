#!/usr/bin/env bash
# golden-watchdog-check.sh: report golden-file drift and watchdog health. Read-only; changes nothing.
# Machine: ThinkCentre (run on the ThinkCentre as user server; uses sudo to read root-owned paths).
# When to use: after pushing house-scripts changes, or when a live script looks wrong.
# Added: 2026-11-08 by Five (agent-improvement project).
# Dry run: this script never changes anything, so --dry-run behaves the same as a normal run.
set -u
REPO=/srv/golden/repo
MANIFEST=$REPO/watchdog/manifest.tsv
rc=0
echo "Watchdog timer: $(systemctl is-active golden-watchdog.timer 2>/dev/null)"
echo "Last watchdog log lines:"
sudo -n tail -n 5 /srv/golden/watchdog.log 2>/dev/null || echo "  (cannot read log)"
echo "Drift check (live vs golden copy):"
if [ ! -r "$MANIFEST" ]; then
  echo "  ERROR   cannot read manifest: $MANIFEST" >&2
  exit 1
fi
while IFS=$'\t' read -r live rel mode; do
  case "$live" in \#*|"") continue;; esac
  if [ ! -f "$live" ]; then
    echo "  MISSING live file: $live"
    rc=1
    continue
  fi
  if ! a=$(sudo -n sha256sum -- "$live") || ! b=$(sha256sum -- "$REPO/$rel"); then
    echo "  ERROR   could not verify $live" >&2
    rc=1
    continue
  fi
  a=${a#\\}
  b=${b#\\}
  if [ "${a%% *}" = "${b%% *}" ]; then
    echo "  OK      $live"
  else
    echo "  DRIFT   $live (watchdog restores within 5 min)"
    rc=1
  fi
done < "$MANIFEST"
echo "Note: files under scripts/ in this repo are NOT in the manifest on purpose; the watchdog never reverts them."
exit "$rc"
