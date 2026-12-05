#!/usr/bin/env bash
# SSH to James's PC over the tailnet tunnel proxy.
# NOTE: ssh runs as root here and would read /root/.ssh by default, so the
# known_hosts path is pinned explicitly to the hatch home copy (which holds
# the PC's long-standing ed25519 key; there was no rekey, 2026-10-12).
export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"
exec ssh -i "$HOME/.ssh/james_pc" \
  -o "ProxyCommand=$HOME/workspace/bin/ssh-proxy-connect.py %h %p" \
  -o "UserKnownHostsFile=$HOME/.ssh/known_hosts" \
  -o ConnectTimeout=30 \
  james@100.88.46.67 "$@"
