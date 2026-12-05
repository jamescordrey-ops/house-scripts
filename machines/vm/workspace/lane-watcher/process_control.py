#!/usr/bin/env python3
"""Cron keepalive using inherited credentials only; no credential files."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from lane_watcher import atomic


def read_control(path, *, report=False):
    try:
        record = json.loads(path.read_text())
        if isinstance(record, dict):
            return record
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        pass
    if report:
        print(f'Ignoring unreadable or malformed {path.name}', file=sys.stderr)
    return {}


def start_time(pid):
    try:
        # The comm field can contain spaces and closing parentheses.
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        return int(fields[19])
    except (OSError, ValueError, IndexError):
        return None


def owned_pid(directory, watch_dir):
    record = read_control(directory / 'process.json')
    pid = record.get('pid')
    if type(pid) is not int or pid <= 0:
        return None
    proc = Path(f'/proc/{pid}')
    try:
        argv = (proc / 'cmdline').read_bytes().split(b'\0')
        if argv[1:2] != [os.fsencode(watch_dir / 'lane_watcher.py')]:
            return None
        args = argv[2:]
        if b'--follow' not in args:
            return None
        state_args = [arg.partition(b'=')[2] if arg.startswith(b'--state-dir=')
                      else args[i+1] for i, arg in enumerate(args)
                      if arg == b'--state-dir' or arg.startswith(b'--state-dir=')]
        if len(state_args) != 1 or not state_args[0]:
            return None
        state = Path(os.fsdecode(state_args[0]))
        if not state.is_absolute():
            state = (proc / 'cwd').readlink() / state
        if state.resolve() != directory.resolve():
            return None
    except (OSError, ValueError, IndexError, RuntimeError):
        return None
    previous = read_control(directory / 'keepalive.json')
    identities = [record['start_time']] if 'start_time' in record else []
    if previous.get('pid') == pid and 'start_time' in previous:
        identities.append(previous['start_time'])
    if identities:
        actual = start_time(pid)
        if any(type(value) is not int or value != actual for value in identities):
            return None
    return pid


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['keepalive','stop'])
    args = ap.parse_args()
    directory = Path(os.environ.get('LANE_WATCH_STATE') or Path.home()/'.local/state/lane-watcher')
    watch_dir = Path(os.environ.get('LANE_WATCH_DIR') or Path.home()/'workspace/lane-watcher')
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    stopped = directory/'STOPPED'
    if args.mode == 'stop':
        stopped.touch()
        pid = owned_pid(directory, watch_dir)
        if pid:
            os.kill(pid, signal.SIGTERM)
        return
    if stopped.exists():
        return
    # The credential never goes to disk or command arguments.
    proxy = os.environ.get('TUNNEL_PROXY', '')
    https_proxy = os.environ.get('HTTPS_PROXY', '')
    if not proxy and https_proxy:
        proxy = https_proxy.rsplit(':', 1)[0] + ':3130'
    fresh = hashlib.sha256(os.fsencode(proxy)).hexdigest()
    previous = read_control(directory/'keepalive.json', report=True)
    heartbeat = read_control(directory/'heartbeat.json').get('time')
    if type(heartbeat) not in (int, float) or (type(heartbeat) is float and not math.isfinite(heartbeat)):
        heartbeat = 0
    pid = owned_pid(directory, watch_dir)
    identity = {key: previous[key] for key in ('pid', 'start_time')
                if key in previous}
    if pid and (heartbeat < time.time()-180 or previous.get('fingerprint') != fresh):
        os.kill(pid, signal.SIGTERM)
        for _ in range(30):
            if owned_pid(directory, watch_dir) is None:
                break
            time.sleep(.1)
        else:
            if stopped.exists():
                return
            raise RuntimeError('old watcher did not stop; no second process launched')
        if stopped.exists():
            return
        pid = None
    if not pid:
        with (directory/'follower.out').open('ab') as output:
            if stopped.exists():
                return
            launched = subprocess.Popen([str(watch_dir/'run-watcher.sh')], stdin=subprocess.DEVNULL,
                                        stdout=output, stderr=output, start_new_session=True)
            # Keep a rejected PID's saved identity until another follower is verified.
            if not identity and type(launched.pid) is int:
                pid = launched.pid
    if pid:
        observed = start_time(pid)
        if observed is not None:
            identity = {'pid': pid, 'start_time': observed}
    atomic(directory/'keepalive.json', {'fingerprint': fresh, 'time': time.time(), **identity})

if __name__ == '__main__':
    main()
