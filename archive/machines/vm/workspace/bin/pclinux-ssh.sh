#!/usr/bin/env bash
# SSH to the PC's Bazzite Linux: VM -> (tailnet, Tailscale SSH) handheld -> (LAN) PC.
export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"
exec ssh -F /home/hatch/.ssh/config pclinux "$@"
