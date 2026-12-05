#!/bin/bash
export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"
exec ssh -F /home/hatch/.ssh/config pclinux-ts "$@"
