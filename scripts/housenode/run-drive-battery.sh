#!/usr/bin/env bash
# Drive-runner battery driver (2026-11-09). Usage: run-drive-battery.sh <model> <provider>
set -u
MODEL="$1"; PROVIDER="$2"
PROMPT="$(cat /var/home/hermes/battery-prompt.txt)"
exec timeout 600 /var/home/hermes/.local/bin/hermes -z "$PROMPT" -m "$MODEL" --provider "$PROVIDER" --yolo
