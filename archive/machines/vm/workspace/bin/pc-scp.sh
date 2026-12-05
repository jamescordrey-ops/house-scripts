#!/usr/bin/env bash
# SCP to/from James's PC over the tailnet tunnel proxy (see pc-ssh.sh note
# about the pinned known_hosts path).
export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"
exec scp -i "$HOME/.ssh/james_pc" \
  -o "ProxyCommand=$HOME/workspace/bin/ssh-proxy-connect.py %h %p" \
  -o "UserKnownHostsFile=$HOME/.ssh/known_hosts" \
  -o ConnectTimeout=30 "$@"
