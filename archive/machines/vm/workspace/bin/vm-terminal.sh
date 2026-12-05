#!/bin/bash
# James's terminal access into the Muse VM.
# Starts ttyd (web terminal, password-protected) on localhost:7681
# and exposes it via a localhost.run public tunnel.
# Usage: vm-terminal.sh start|stop|status
# The public URL is printed on start (changes each time unless a
# localhost.run account key is added with -i).

PORT=7681
TTYD_USER="james"
TTYD_PASS="PIidqHDoNBgDU3wsskXw"
PIDDIR="$HOME/workspace/var/vm-terminal"
LOGDIR="$HOME/workspace/var/vm-terminal/logs"

start() {
  mkdir -p "$PIDDIR" "$LOGDIR"
  export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3128"
  # 1. web terminal server (custom python pty bridge), localhost only, basic auth
  if [ -f "$PIDDIR/term.pid" ] && kill -0 "$(cat "$PIDDIR/term.pid")" 2>/dev/null; then
    echo "term server already running (pid $(cat "$PIDDIR/term.pid"))"
  else
    python3 "$HOME/workspace/bin/vm-term-server.py" >"$LOGDIR/term.log" 2>&1 &
    echo $! > "$PIDDIR/term.pid"
    echo "term server started on 127.0.0.1:$PORT"
  fi
  sleep 1
  # 2. public tunnel via localhost.run (outbound SSH through the proxy)
  if [ -f "$PIDDIR/tunnel.pid" ] && kill -0 "$(cat "$PIDDIR/tunnel.pid")" 2>/dev/null; then
    echo "tunnel already running (pid $(cat "$PIDDIR/tunnel.pid"))"
  else
    ssh -i "$HOME/.ssh/localhost_run" \
      -o "ProxyCommand=$HOME/workspace/bin/ssh-proxy-connect.py %h %p" \
      -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
      -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
      -R 80:localhost:$PORT localhost.run \
      >"$LOGDIR/tunnel.log" 2>&1 &
    echo $! > "$PIDDIR/tunnel.pid"
    echo "tunnel starting, waiting for public URL..."
    for i in $(seq 1 30); do
      URL=$(grep -o 'https://[a-z0-9]*\.lhr\.life' "$LOGDIR/tunnel.log" | head -1)
      if [ -n "$URL" ]; then
        echo "PUBLIC URL: $URL"
        echo "Login: $TTYD_USER / $TTYD_PASS"
        echo "$URL" > "$PIDDIR/public-url.txt"
        return 0
      fi
      sleep 2
    done
    echo "tunnel did not report a URL in 60s, check $LOGDIR/tunnel.log"
    return 1
  fi
  URL=$(cat "$PIDDIR/public-url.txt" 2>/dev/null)
  [ -n "$URL" ] && echo "PUBLIC URL: $URL" && echo "Login: $TTYD_USER / $TTYD_PASS"
}

stop() {
  for name in tunnel term ttyd; do
    if [ -f "$PIDDIR/$name.pid" ]; then
      kill "$(cat "$PIDDIR/$name.pid")" 2>/dev/null && echo "stopped $name"
      rm -f "$PIDDIR/$name.pid"
    fi
  done
  rm -f "$PIDDIR/public-url.txt"
}

status() {
  for name in term tunnel ttyd; do
    if [ -f "$PIDDIR/$name.pid" ] && kill -0 "$(cat "$PIDDIR/$name.pid")" 2>/dev/null; then
      echo "$name: running (pid $(cat "$PIDDIR/$name.pid"))"
    else
      echo "$name: not running"
    fi
  done
  URL=$(cat "$PIDDIR/public-url.txt" 2>/dev/null)
  [ -n "$URL" ] && echo "public URL: $URL"
}

case "$1" in
  start) start ;;
  stop) stop ;;
  status) status ;;
  *) echo "usage: $0 start|stop|status" ;;
esac
