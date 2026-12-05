#!/usr/bin/env bash
set -euo pipefail
exec "${LANE_WATCH_DIR:-$HOME/workspace/lane-watcher}/keepalive.sh"
