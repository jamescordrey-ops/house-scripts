#!/bin/bash
# SSH to Stephen's PC (tailnet name: bazzite, IP may change after rename; use IP arg if needed)
export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"
HOST="${STEVEN_HOST:-100.66.9.93}"
exec ssh -F /home/hatch/.ssh/config \
  -o ProxyCommand="/home/hatch/workspace/bin/ssh-proxy-connect.py %h %p" \
  -o UserKnownHostsFile=/home/hatch/.ssh/known_hosts \
  -o StrictHostKeyChecking=accept-new \
  -o ConnectTimeout=30 \
  -o ServerAliveInterval=20 -o ServerAliveCountMax=6 \
  bazzite@"$HOST" "$@"
