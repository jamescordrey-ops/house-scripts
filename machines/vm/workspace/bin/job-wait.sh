#!/usr/bin/env bash
# job-wait.sh <ssh-alias> <remote-job-dir> [timeout-minutes]
#
# ONE blocking wait for a seat job to finish, instead of a polling loop.
# Opens a single ssh session that sleeps on the remote side until the job
# dir's result.txt appears (the universal terminal carrier for seat jobs),
# then prints its first lines once and exits. Run it as one backgrounded
# exec; the runtime delivers the result when it exits. Costs one tool call
# total, however long the job runs.
set -u
if [[ $# -lt 2 || $# -gt 3 || -z "$1" || "$1" == -* || -z "$2" ]]; then
  echo 'Usage: job-wait.sh <ssh-alias> <remote-job-dir> [timeout-minutes]' >&2
  exit 2
fi
alias_name=$1
tmo=${3:-55}
if [[ ! "$tmo" =~ ^0*([0-9]+)$ ]]; then
  echo 'job-wait: timeout must be a whole number of minutes' >&2
  exit 2
fi
tmo=${BASH_REMATCH[1]}
path=$2/result.txt
# Quote for the remote shell, including single quotes in the path.
quoted_path="'${path//\'/\'\\\'\'}'"
export TUNNEL_PROXY="${HTTPS_PROXY%:*}:3130"
ssh -F /home/hatch/.ssh/config -o ServerAliveInterval=30 -o ServerAliveCountMax=4 "$alias_name" \
  "end=\$(( \$(date +%s) + $tmo * 60 )); while [ ! -f $quoted_path ]; do if [ \$(date +%s) -ge \$end ]; then echo JOB-WAIT-TIMEOUT; exit 2; fi; sleep 45; done; echo JOB-FINISHED; head -n 5 -- $quoted_path"
