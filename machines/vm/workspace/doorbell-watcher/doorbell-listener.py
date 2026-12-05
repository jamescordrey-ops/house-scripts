#!/usr/bin/env python3
"""Doorbell pull listener (framework-trigger-2).

Transport (changed from framework-trigger-1's staged push design): the
kick's push route terminates on Five's VM, whose Tailscale is client-only
and accepts no inbound connections, so no kick can ever arrive. Instead
this listener runs ON the VM as a long-running follower and PULLS: every
poll it tails each watcher host's ring log over Five's
existing outbound SSH route. KICK_MODE stays 'stream' on the watcher
hosts; in that mode the watchers already log every ring locally, and the
kick script's own stream message describes this design ("VM listener
pulls it"). Nothing on the watcher hosts changes.

Each wake (one poll):
  1. pulls the tail of each watcher host's ring.log over SSH (plain
     tail as the SSH user; the log is readable without sudo) and parses
     the RING lines,
  2. drops every ring identity already in its processed set (identity
     dedupe: host label + finish-file path + ring epoch-ms; identities
     are retained 7 days), and marks rings older than 120 seconds
     processed without firing them,
  3. groups the rest per host into bursts (rings within 2 s of the
     previous ring from the same host are one burst, mirroring the
     watcher's 1.0 s kick coalescing with margin),
  4. fires exactly one ordinary conveyor cycle per burst through the
     conveyor's own control surface, api_ctl.py cycle on the
     ThinkCentre, passing the burst's ring identity as the trigger,
  5. marks a burst's identities processed only after its cycle call
     returns success, so a failed cycle is retried by a later poll
     instead of being silently dropped.

First ever run seeds: every identity visible in the pulled logs is
marked processed and no cycle fires, so landing (or restarting) the
listener cannot replay history as fresh rings. Seeding happens only
on a wake where every host's pull succeeded: a seed recorded against
failed pulls would leave the failed hosts' history looking fresh on
their first successful pull. While any pull fails and no state
exists, the listener writes no state and retries on its normal
cadence. State persists in
DOORBELL_STATE_DIR (default /var/lib/doorbell) across restarts.
After state exists, seeded_hosts tracks each host separately: a newly
added host seeds on its first successful pull without replaying history.

The listener binds no network port and accepts no inbound connection.
Ring logs are pulled over outbound SSH; the trigger leaves over SSH.
"""
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

STATE_DIR = Path(os.environ.get('DOORBELL_STATE_DIR', '/var/lib/doorbell'))
STATE_FILE = STATE_DIR / 'listener-state.json'
LOG_FILE = STATE_DIR / 'listener.log'
LOCK_FILE = STATE_DIR / 'listener.lock'
KICK_FILES = ('kick', 'kick-handheld', 'kick-thinkcentre')
# label -> (SSH target, remote ring-log path)
HOSTS = {
    'handheld': ('handheld-ts', '/var/log/doorbell/ring.log'),
    'thinkcentre': ('thinkcentre-ts', '/var/log/doorbell/ring.log'),
    'pc': ('pclinux-ts', '/home/bazzite/.local/state/doorbell/ring.log'),
}
SSH_CONFIG = '/home/hatch/.ssh/config'
API_CTL = '/srv/archive/windmill-stack/pilot/conveyor/source/conveyor/api_ctl.py'
# Relay-drop channel (Five-Six fast channel, installed 2026-11-25): the
# ThinkCentre drop watcher appends one JSON line per new drop to this
# log. The listener tails it over the same outbound SSH route as the
# ring logs, dedupes on the drop file name in its state ('relay_seen'),
# and logs one 'relay-drop wake' line per new drop from Six.
RELAY_HOST = 'thinkcentre'
RELAY_REMOTE_PATH = '/srv/archive/windmill-stack/relay-drop/events/drops.jsonl'
RELAY_PULL_LINES = 200
RELAY_SEEN_CAP = 500
BURST_GAP_MS = 2000
RETENTION_MS = 7 * 24 * 3600 * 1000
# Allow one ~58-second cycle plus 10-second polling and pull margin.
MAX_RING_AGE_MS = 120_000
PULL_LINES = 2000
POLL_SECONDS = float(os.environ.get('DOORBELL_POLL_SECONDS', '10'))

RING_RE = re.compile(r'^(\d+)\.(\d{3}) \d{2}:\d{2}:\d{2} RING (\S+) file (.+)$')


def log(msg):
    line = '%.3f %s %s' % (time.time(), time.strftime('%H:%M:%S'), msg)
    try:
        with open(LOG_FILE, 'a') as f:
            f.write(line + '\n')
    except OSError:
        pass
    print(line, flush=True)


def identity_key(ident):
    return '%s|%d|%s' % (ident['host'], ident['ring_epoch_ms'], ident['finish_file'])


def parse_rings(text):
    """RING file lines -> identity dicts, in file order. HEARTBEAT, KICK,
    and ROTATE lines are not rings."""
    out = []
    for line in text.splitlines():
        m = RING_RE.match(line.strip())
        if m:
            sec, ms, host, path = m.groups()
            out.append({'host': host, 'finish_file': path,
                        'ring_epoch_ms': int(sec) * 1000 + int(ms)})
    return out


def group_bursts(identities):
    """Per host, rings within BURST_GAP_MS of the previous ring are one
    burst. Returns bursts in ring-time order; a burst is a list of
    identities from one host."""
    by_host = {}
    for ident in identities:
        by_host.setdefault(ident['host'], []).append(ident)
    bursts = []
    for host, idents in by_host.items():
        idents.sort(key=lambda i: i['ring_epoch_ms'])
        current = [idents[0]]
        for ident in idents[1:]:
            if ident['ring_epoch_ms'] - current[-1]['ring_epoch_ms'] <= BURST_GAP_MS:
                current.append(ident)
            else:
                bursts.append(current)
                current = [ident]
        bursts.append(current)
    bursts.sort(key=lambda b: b[0]['ring_epoch_ms'])
    return bursts


def plan(state, pulled):
    """Pure dedupe + burst planning.

    state: {'seeded': bool, 'processed': {identity_key: marked_ms}}
    processed values are the time the identity was marked, NOT the
    ring's own epoch: pruning by ring epoch let a ring older than
    RETENTION_MS that was still inside the pull tail look fresh again
    after pruning and re-fire on every wake (grade finding B1,
    2026-11-15). Rings older than MAX_RING_AGE_MS are stamped
    processed without firing so they stay deduped while they remain
    visible in the tail.
    pulled: flat list of identities from all hosts' logs.
    Returns (bursts, new_processed, seeded_now). On the first run
    (not seeded) every pulled identity is marked processed and no
    burst is returned."""
    now_ms = int(time.time() * 1000)
    processed = {k: v for k, v in state.get('processed', {}).items()
                 if now_ms - v <= RETENTION_MS}
    if not state.get('seeded'):
        for ident in pulled:
            processed[identity_key(ident)] = now_ms
        return [], processed, True
    fresh = []
    for ident in pulled:
        key = identity_key(ident)
        if key in processed:
            continue
        if now_ms - ident['ring_epoch_ms'] > MAX_RING_AGE_MS:
            processed[key] = now_ms
            continue
        fresh.append(ident)
    return group_bursts(fresh), processed, False


def trigger_for(burst):
    first = burst[0]
    return {'source': 'doorbell', 'host': first['host'],
            'finish_file': first['finish_file'],
            'ring_epoch_ms': first['ring_epoch_ms'],
            'burst': burst}


def ssh_base():
    env = dict(os.environ)
    if 'TUNNEL_PROXY' not in env and 'HTTPS_PROXY' in env:
        env['TUNNEL_PROXY'] = env['HTTPS_PROXY'].rsplit(':', 1)[0] + ':3130'
    return env


def pull_ring_log(host):
    # Pull transport: plain tail as the SSH user. Each host's log is
    # readable by its SSH user without sudo; the PC uses a user-local log.
    # Returns the parsed identities on success (possibly an empty
    # list), or None when the pull failed, so callers can tell a
    # failed pull apart from a log with no rings in it.
    target, remote_path = HOSTS[host]
    cmd = ['ssh', '-F', SSH_CONFIG, '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
           target, 'tail -n %d %s' % (PULL_LINES, shlex.quote(remote_path))]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=40, env=ssh_base())
    except subprocess.TimeoutExpired:
        log('pull %s timed out' % host)
        return None
    if r.returncode != 0:
        log('pull %s failed rc=%d %s' % (host, r.returncode, r.stderr.strip()[-160:]))
        return None
    return parse_rings(r.stdout)


def pull_relay_events():
    # Tail the relay-drop event log as the SSH user (readable without
    # sudo). Returns the parsed relay-drop events on success (possibly
    # an empty list), or None when the pull failed.
    target = HOSTS[RELAY_HOST][0]
    cmd = ['ssh', '-F', SSH_CONFIG, '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
           target, 'tail -n %d %s' % (RELAY_PULL_LINES, shlex.quote(RELAY_REMOTE_PATH))]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=40, env=ssh_base())
    except subprocess.TimeoutExpired:
        log('pull relay-drop timed out')
        return None
    if r.returncode != 0:
        log('pull relay-drop failed rc=%d %s' % (r.returncode, r.stderr.strip()[-160:]))
        return None
    events = []
    for line in r.stdout.splitlines():
        if '"relay-drop"' not in line:
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if (isinstance(ev, dict) and ev.get('event') == 'relay-drop'
                and isinstance(ev.get('file'), str) and ev['file']):
            events.append(ev)
    return events


def fire_cycle(trigger):
    remote = 'python3 %s cycle %s' % (API_CTL, shlex.quote(json.dumps(trigger)))
    cmd = ['ssh', '-F', SSH_CONFIG, '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
           'thinkcentre-ts', remote]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900, env=ssh_base())
    except subprocess.TimeoutExpired:
        log('cycle host=%s ring_epoch_ms=%d timed out' % (
            trigger['host'], trigger['ring_epoch_ms']))
        return False
    log('cycle host=%s ring_epoch_ms=%d rc=%d secs=%.1f out=%s' % (
        trigger['host'], trigger['ring_epoch_ms'], r.returncode,
        time.time() - t0, (r.stdout.strip() or r.stderr.strip())[-240:]))
    return r.returncode == 0


def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {'seeded': False, 'processed': {}}


def save_state(state):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps(state))
    tmp.replace(STATE_FILE)


def consume_kicks():
    # Kept from the staged design: in pull mode no kick files ever land
    # in STATE_DIR, so this is a no-op; it costs nothing and keeps the
    # one-shot path identical to the tested core.
    seen = []
    for name in KICK_FILES:
        p = STATE_DIR / name
        if p.exists():
            seen.append(name)
            try:
                p.unlink()
            except OSError:
                pass
    return seen


def beat():
    # Heartbeat for the keepalive's stale test. The wake log line is
    # written before cycles fire, and a cycle can run for minutes, so
    # the log alone makes a working listener look stale. The
    # keepalive reads this file's mtime instead.
    try:
        (STATE_DIR / 'heartbeat').touch()
    except OSError:
        pass


def wake():
    beat()
    kicked = consume_kicks()
    pulled = []
    pulled_by_host = {}
    pull_failed = False
    for host in HOSTS:
        got = pull_ring_log(host)
        if got is None:
            pull_failed = True
        else:
            pulled_by_host[host] = got
            pulled.extend(got)
    state = load_state()
    if pull_failed and not state.get('seeded'):
        # Never seed from a partial picture: the identities of a host
        # whose pull failed are absent from `pulled`, so seeding now
        # would make that host's whole history look fresh on its
        # first successful pull and replay it as cycles. Write no
        # state; the next wake retries on the normal cadence.
        log('wake kicks=%s seed deferred: a ring-log pull failed; no state written'
            % (kicked,))
        return 0
    # Relay-drop source: seed silently on first sight (no wakes on
    # history); after that, one log line per new drop file. Drops from
    # Five are recorded but never logged as wakes (per the design).
    relay_events = pull_relay_events()
    relay_seen = state.get('relay_seen')
    relay_new_seen = relay_seen
    if relay_events is not None:
        if relay_seen is None:
            relay_new_seen = [e['file'] for e in relay_events][-RELAY_SEEN_CAP:]
            log('relay-drop source seeded with %d known events; no wakes fired'
                % len(relay_new_seen))
        else:
            known = set(relay_seen)
            relay_new_seen = list(relay_seen)
            for ev in relay_events:
                if ev['file'] in known:
                    continue
                known.add(ev['file'])
                relay_new_seen.append(ev['file'])
                if ev.get('from') != 'five':
                    log('relay-drop wake file=%s from=%s ok=%s subject=%s'
                        % (ev['file'], ev.get('from'), ev.get('ok'),
                           str(ev.get('subject', ''))[:120]))
            relay_new_seen = relay_new_seen[-RELAY_SEEN_CAP:]
    if 'seeded_hosts' in state:
        seeded_hosts = set(state['seeded_hosts'])
    elif state.get('seeded'):
        # Legacy global seeding covered the original two hosts. Preserve
        # their behavior even with empty/pruned histories; recognize PC
        # too if a previous version already recorded its identities.
        seeded_hosts = {'handheld', 'thinkcentre'}
        seeded_hosts.update(key.split('|', 1)[0]
                            for key in state.get('processed', {}))
    else:
        seeded_hosts = set()
    if state.get('seeded'):
        marked_ms = int(time.time() * 1000)
        processed = dict(state.get('processed', {}))
        for host, identities in pulled_by_host.items():
            if host not in seeded_hosts:
                for ident in identities:
                    processed[identity_key(ident)] = marked_ms
                seeded_hosts.add(host)
        state = dict(state, processed=processed)
    else:
        # The guard above guarantees a complete first-run picture.
        seeded_hosts.update(pulled_by_host)
    bursts, processed, seeded_now = plan(state, pulled)
    new_state = {'seeded': True, 'seeded_hosts': sorted(seeded_hosts), 'processed': processed}
    if relay_new_seen is not None:
        new_state['relay_seen'] = relay_new_seen
    if seeded_now:
        log('wake kicks=%s seeded with %d known identities; no cycles fired'
            % (kicked, len(processed)))
        save_state(new_state)
        return 0
    log('wake kicks=%s pulled=%d fresh_bursts=%d' % (kicked, len(pulled), len(bursts)))
    for burst in bursts:
        beat()
        if fire_cycle(trigger_for(burst)):
            marked_ms = int(time.time() * 1000)
            for ident in burst:
                processed[identity_key(ident)] = marked_ms
            save_state(new_state)
        else:
            log('cycle failed for burst at %d; identities left unprocessed for a later wake'
                % burst[0]['ring_epoch_ms'])
    save_state(new_state)
    return 0


def follow():
    """Long-running pull loop: hold the lock for the process lifetime
    and wake every POLL_SECONDS. A failed wake is logged and the loop
    continues; dedupe state makes every retry safe."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOCK_FILE, 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            log('another listener instance holds the lock; exiting')
            return 0
        log('pull follower started; poll=%.1fs hosts=%s' % (POLL_SECONDS, ','.join(HOSTS)))
        while True:
            try:
                wake()
            except Exception as e:  # never let one bad poll kill the follower
                log('wake error %r; continuing' % (e,))
            time.sleep(POLL_SECONDS)


def main():
    if '--follow' in sys.argv:
        return follow()
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOCK_FILE, 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            log('another listener instance holds the lock; exiting')
            return 0
        for _ in range(5):
            wake()
            if not any((STATE_DIR / name).exists() for name in KICK_FILES):
                break
    return 0


if __name__ == '__main__':
    sys.exit(main())
