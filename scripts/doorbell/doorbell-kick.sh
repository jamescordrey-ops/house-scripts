#!/usr/bin/env bash
# Touch the kick file on Five's VM over ssh. One attempt, no retry: a miss
# degrades to the 15 minute sweep. Config: /etc/doorbell/kick.env or ~/.config/doorbell/kick.env
for f in /etc/doorbell/kick.env "$HOME/.config/doorbell/kick.env"; do [ -r "$f" ] && . "$f"; done
[ "${KICK_MODE:-push}" = stream ] && { echo "stream route: ring is in the log, VM listener pulls it"; exit 0; }
exec ssh -o BatchMode=yes -o ConnectTimeout=6 -o StrictHostKeyChecking=accept-new \
  -o UserKnownHostsFile="${KICK_KNOWN_HOSTS:-$HOME/.ssh/known_hosts}" \
  ${KICK_KEY:+-i "$KICK_KEY" -o IdentitiesOnly=yes} -p "${KICK_PORT:-22}" \
  "${KICK_USER:-doorbell}@${KICK_HOST:-100.127.111.97}" "${KICK_REMOTE_CMD:-touch /var/lib/doorbell/kick}"
