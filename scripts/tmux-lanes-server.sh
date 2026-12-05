#!/usr/bin/env bash
# tmux-lanes-server.sh: own the dedicated tmux server (socket name
# "lanes") that the Claude job driver uses, so the server lives in the
# tmux-lanes.service user unit cgroup instead of in whichever transient
# job unit happened to spawn it. On 2026-11-15 the default tmux server
# died four times mid-job because it had been spawned inside a job
# unit (recorder-grade-1.service at 22:32:48, chief-handheld-s2 at
# 22:43:56) and systemd control-group cleanup killed it when that
# unit finished, taking every other lanes session with it.
# Run by tmux-lanes.service; not meant to be run by hand.
set -u
tmux -L lanes new-session -d -s keepalive "exec sleep infinity" 2>/dev/null || true
while tmux -L lanes has-session -t keepalive 2>/dev/null; do
  sleep 5
done
echo "tmux lanes server exited" >&2
exit 1
