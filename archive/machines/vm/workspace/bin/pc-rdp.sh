#!/bin/bash
# Live RDP view of bazzite-pc's desktop (KRDP server on the PC, port 3389).
# Renders into a virtual X display (:99, Xvnc) on the VM; grab frames with:
#   DISPLAY=:99 ffmpeg -y -loglevel error -f x11grab -video_size 1400x900 -i :99 -frames:v 1 out.png
# Requires freerdp2-x11 on the VM (apt; if the VM rootfs reset ate it, reinstall or use the PC-download route).
set -e
export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"
python3 -c "import socket; socket.create_connection(('127.0.0.1',13389),timeout=3)" 2>/dev/null || {
  (ssh -F /home/hatch/.ssh/config -L 13389:127.0.0.1:3389 -N pclinux-ts > /tmp/rdp-fwd.log 2>&1 &); sleep 4; }
pgrep -f "Xvnc :99" >/dev/null || { rm -f /tmp/.X99-lock; (Xvnc :99 -geometry 1400x900 -rfbport 5999 -SecurityTypes None -AlwaysShared > /tmp/xvnc.log 2>&1 &); sleep 3; }
pgrep -x xfreerdp >/dev/null || (DISPLAY=:99 xfreerdp /v:127.0.0.1:13389 /u:bazzite /p:bazzite /cert:ignore /sec:tls > /tmp/rdp-client.log 2>&1 &)
sleep 2
pgrep -x xfreerdp >/dev/null && echo "RDP session up" || { echo "RDP client failed"; tail -3 /tmp/rdp-client.log; exit 1; }
