#!/bin/bash
# hw.sh - hardware-level input on James's PC (ydotool/uinput) + screen shots.
# Usage:
#   hw.sh move DX DY        relative pointer move (lands ~1.25x at ~380px)
#   hw.sh click             left click at the current pointer position
#   hw.sh key CODE          one key tap by evdev code (Down=108 Enter=28 Esc=1)
#   hw.sh shot NAME         spectacle shot with pointer drawn, saved to
#                           ~/workspace/fssa-check/NAME.png (default hw-shot)
# Steering rule: always close the loop with a shot + visual grounding.
set -u
ENVSET='export XDG_RUNTIME_DIR=/run/user/1000 DISPLAY=:0 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus XAUTHORITY=$(pgrep -a Xwayland | grep -o "/run/user/1000/xauth_[^ ]*" | head -1)'
export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"
SSH="ssh -F /home/hatch/.ssh/config -o ConnectTimeout=15 pclinux-ts"
case "${1:-}" in
  move)  $SSH "$ENVSET; ydotool mousemove -x $2 -y $3" ;;
  click) $SSH "$ENVSET; ydotool click 0xC0" ;;
  key)   $SSH "$ENVSET; ydotool key $2:1 $2:0" ;;
  shot)
    name="${2:-hw-shot}"
    $SSH "$ENVSET; spectacle -b -n -p -o /tmp/$name.png" >/dev/null 2>&1
    scp -F /home/hatch/.ssh/config "pclinux-ts:/tmp/$name.png" ~/workspace/fssa-check/"$name".png
    echo ~/workspace/fssa-check/"$name".png
    ;;
  *) echo "usage: hw.sh move DX DY | click | key CODE | shot NAME" >&2; exit 2 ;;
esac
