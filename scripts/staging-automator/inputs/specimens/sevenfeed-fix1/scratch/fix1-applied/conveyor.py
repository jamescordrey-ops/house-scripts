"""Windmill-owned package conveyor. One cycle is restartable and serialized."""
import base64
from contextvars import ContextVar
from datetime import datetime
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import tempfile
import time
from types import ModuleType
from zoneinfo import ZoneInfo

ROOT = Path('/pilot/conveyor')
KEY = '/windmill-keys/windmill-lane'
HOST = 'bazzite@100.64.0.1'
KNOWN = '100.64.0.1 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGJKNVVg5pwu8ja9G/1Wi0v9dfkuUh1fB3zTt8UJ2q48\n'
ROUTES = {
    'handheld': (KEY, HOST, KNOWN),
    'pc': ('/windmill-keys/windmill-pc', 'bazzite@192.168.1.10',
           '192.168.1.10 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICcVs7rj/kAquQVtid2NDSvnbImfzUpH5ibWPT2x05uD\n'),
}
# Both addresses use the existing pinned host key and dedicated identity.
LAN_HOSTS = {'handheld': 'bazzite@192.168.1.10', 'pc': 'bazzite@192.168.1.10'}
TAILSCALE_HOSTS = {'handheld': HOST, 'pc': 'bazzite@100.64.0.1'}
MACHINE_CONCURRENCY_CAP = {'handheld': 5, 'pc': 5}
ROUTE_ENABLED = {'handheld': True, 'pc': True}
BREAKER_FAILURE_THRESHOLD = 2
BREAKER_COOLDOWN_SECONDS = 120
TRANSPORT_TIMEOUT_SECONDS = 45
BREAKER = {}

FAMILY_MODELS = {'codex': ('gpt-6.2-sol', 'gpt-6.2-astra', 'gpt-6.1-terra'),
                 'claude': ('opus', 'sonnet', 'fable'),
                 'hermes': None, 'dsh': None, 'five': None}
TERMINAL = ('accepted', 'rejected', 'cancelled', 'blocked')
DRIVEN = ('windmill', 'conveyor', 'external')

HISTORY_MAX_BYTES = 10_000_000
DEAD_SECONDS = 600
SUSPECT_WINDOW_SECONDS = 600
CHIEF_OFFER_MODE = 'shadow'  # disabled, shadow, enabled
CHIEF_STALL_TIMEOUT_S = 1800
CHIEF_OFFER_ORDER = ('seven', 'eight')
LANE_SOURCE = Path(__file__).with_name('lane_ctl.py')
BRIEF_PREFLIGHT_SOURCE = Path(__file__).with_name('brief_preflight.py')
# Enabled for the generation-5 canary by Five's deployment (2026-11-17);
# the flag only takes effect for homes whose profile says ingest enabled.
CHIEF_STREAM_INGEST_ENABLED = True
_CHIEF_RPC_DEADLINE = ContextVar('chief_rollout_deadline', default=None)


_ADMISSION_PAYLOAD = r'''
import datetime, json, math, os, stat, sys, time
from pathlib import Path
from zoneinfo import ZoneInfo

LIMIT = 64 * 1024 * 1024
MAX_ENTRIES = 20000
CONTROLS = {
    'pc': ('chief/allowance-pc.json', 'chief-eight/allowance-eight.json',
           'chief-nine/allowance-nine.json', 'chief-ten/allowance-ten.json'),
    'handheld': ('chief-seven/allowance-seven.json', 'chief/allowance-handheld.json',
                 'chief-nine/allowance-nine.json', 'chief-ten/allowance-ten.json'),
}

def bounded_read(path, limit):
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError()
        body = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    if len(body) != info.st_size or fingerprint(info) != fingerprint(after):
        raise ValueError()
    if fingerprint(info) != fingerprint(path.stat(follow_symlinks=False)):
        raise ValueError()
    return body, info

def fingerprint(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)

def newest(root):
    # Bounded depth matches the staged lane probe: year/month/day/file.
    if not stat.S_ISDIR(root.stat(follow_symlinks=False).st_mode):
        raise ValueError()
    pending = [(root, 0)]
    visited = 0
    picked = None
    tied = False
    while pending:
        path, depth = pending.pop()
        with os.scandir(path) as listing:
            for entry in listing:
                visited += 1
                if visited > MAX_ENTRIES:
                    raise ValueError()
                if depth < 3 and entry.name.isascii() and entry.name.isdecimal():
                    if not entry.is_dir(follow_symlinks=False):
                        raise ValueError()
                    pending.append((Path(entry.path), depth + 1))
                elif depth == 3 and entry.name.endswith('.jsonl'):
                    if not entry.is_file(follow_symlinks=False):
                        raise ValueError()
                    meta = entry.stat(follow_symlinks=False)
                    if picked is None or meta.st_mtime_ns > picked[1].st_mtime_ns:
                        picked, tied = (Path(entry.path), meta), False
                    elif meta.st_mtime_ns == picked[1].st_mtime_ns:
                        tied = True
    if picked is None or tied:
        raise ValueError()
    return picked

def percent(value):
    return type(value) in (int, float) and 0 <= value <= 100 and math.isfinite(value)

def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError()
        out[key] = value
    return out

def collect(home, machine, challenge):
    started = time.time()
    date = datetime.datetime.fromtimestamp(started, ZoneInfo('America/New_York')).date().isoformat()
    root = home / '.codex/sessions'
    if not stat.S_ISDIR(root.parent.stat(follow_symlinks=False).st_mode):
        raise ValueError()
    path, initial = newest(root)
    body, actual = bounded_read(path, LIMIT)
    if not body.endswith(b'\n') or fingerprint(initial) != fingerprint(actual):
        raise ValueError()
    sample = None
    for line in body.splitlines():
        if len(line) > 1024 * 1024:
            raise ValueError()
        if b'rate_limits' not in line:
            continue
        row = json.loads(line, object_pairs_hook=unique)
        if row.get('type') != 'event_msg':
            continue
        limits = row['payload'].get('rate_limits')
        if limits is None:
            continue
        primary = limits.get('primary')
        if primary is None:
            continue
        used, window, reset = primary['used_percent'], primary['window_minutes'], primary['resets_at']
        stamp = datetime.datetime.fromisoformat(row['timestamp'].replace('Z', '+00:00'))
        if (not percent(used) or type(window) is not int or window != 10080
                or type(reset) is not int or stamp.utcoffset() != datetime.timedelta(0)):
            raise ValueError()
        epoch = stamp.timestamp()
        if not epoch < reset or (sample and epoch < sample[1]):
            raise ValueError()
        sample = (used, epoch, reset)
    if sample is None:
        raise ValueError()
    controls = set()
    control_mtimes = []
    for relative in CONTROLS[machine]:
        try:
            path_ = home / relative
            if not stat.S_ISDIR(path_.parent.stat(follow_symlinks=False).st_mode):
                raise ValueError()
            body, control_meta = bounded_read(path_, 65536)
        except FileNotFoundError:
            continue
        control = json.loads(body, object_pairs_hook=unique)
        if control['date'] != date:
            continue
        start, cap = control['day_start_used'], control['global_daily_cap']
        if control.get('written_by') != 'Five' or not percent(start) or not percent(cap):
            raise ValueError()
        controls.add((start, cap))
        control_mtimes.append(control_meta.st_mtime_ns / 1e9)
    if len(controls) != 1:
        raise ValueError()
    final_path, final = newest(root)
    if path != final_path or fingerprint(initial) != fingerprint(final):
        raise ValueError()
    finish = time.time()
    start, cap = controls.pop()
    return {'challenge': challenge, 'date': date, 'scan_start': started, 'scan_finish': finish,
            'sample_mtime': initial.st_mtime_ns / 1e9, 'used_percent': sample[0],
            'sample_at': sample[1], 'resets_at': sample[2], 'control_mtime': min(control_mtimes),
            'day_start_used': start, 'global_daily_cap': cap}

if __name__ == '__main__':
    try:
        result = collect(Path.home(), MACHINE, CHALLENGE)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        result = None
    print(json.dumps(result, allow_nan=False))
'''

_ADMISSION_TIMEZONE = ZoneInfo('America/New_York')
_ADMISSION_ROUND_TRIP = 10
_ADMISSION_DECISION_AGE = 24
_ADMISSION_SAMPLE_AGE = 120
_ADMISSION_CLOCK_MARGIN = 1
_PENDING_GRADES = ContextVar('admission_pending_grades', default=False)
_ADMISSION_HELD = object()


def _read_admission_host(machine, challenge):
    """Separate transport: fixed source, existing trust, no dispatch accounting."""
    key, _, known = ROUTES[machine]
    program = ('MACHINE = ' + repr(machine) + '\nCHALLENGE = ' + repr(challenge) +
               '\n' + _ADMISSION_PAYLOAD)
    for address in (LAN_HOSTS[machine], TAILSCALE_HOSTS[machine]):
        host = address.split('@', 1)[-1]
        with tempfile.TemporaryDirectory() as directory:
            known_hosts = Path(directory) / 'known_hosts'
            known_hosts.write_text(host + ' ' + known.split(' ', 1)[1])
            try:
                proc = subprocess.run(
                    ['ssh', '-F', '/dev/null', '-i', key, '-o', 'IdentitiesOnly=yes',
                     '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8',
                     '-o', 'StrictHostKeyChecking=yes', '-o', 'GlobalKnownHostsFile=/dev/null',
                     '-o', 'UserKnownHostsFile=' + str(known_hosts), address, 'python3', '-'],
                    input=program, text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    timeout=_ADMISSION_ROUND_TRIP,
                )
            except subprocess.TimeoutExpired:
                continue
            if proc.returncode == 255:
                continue
            if proc.returncode or len(proc.stdout) > 2048:
                return None
            return json.loads(proc.stdout)
    return None


def _bounded_number(number, minimum, maximum):
    return type(number) in (int, float) and minimum <= number <= maximum and math.isfinite(number)


def _checked_admission_observation(raw, challenge, sent, received):
    keys = {'challenge', 'date', 'scan_start', 'scan_finish', 'sample_mtime',
            'sample_at', 'resets_at', 'used_percent', 'day_start_used', 'global_daily_cap', 'control_mtime'}
    if type(raw) is not dict or set(raw) != keys or raw['challenge'] != challenge:
        return None
    if type(raw['date']) is not str or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', raw['date']):
        return None
    margin = _ADMISSION_CLOCK_MARGIN
    if not all(_bounded_number(raw[k], sent - margin, received + margin)
               for k in ('scan_start', 'scan_finish')):
        return None
    # The remote scan is enclosed by the local request. Its timestamp
    # endpoints give an offset interval; reject if that interval cannot
    # establish clocks within our margin, rather than assuming midpoint.
    offset_low = raw['scan_finish'] - received
    offset_high = raw['scan_start'] - sent
    if (raw['scan_start'] > raw['scan_finish'] or received < sent or
            not -margin <= offset_low <= offset_high <= margin):
        return None
    if not all(_bounded_number(raw[k], 0, raw['scan_finish'] + margin)
               for k in ('sample_mtime', 'sample_at', 'control_mtime')):
        return None
    if raw['sample_at'] > raw['sample_mtime'] + margin:
        return None
    if not all(_bounded_number(raw[k], 0, 100) for k in
               ('used_percent', 'day_start_used', 'global_daily_cap')):
        return None
    if (type(raw['resets_at']) is not int or not raw['sample_at'] < raw['resets_at']
            <= raw['sample_at'] + 7 * 86400 + margin or
            raw['control_mtime'] < raw['resets_at'] - 7 * 86400 + margin):
        return None
    return {key: raw[key] for key in sorted(keys - {'challenge'})}


def admission_decision(stage):
    """Return (hold reason or None, bounded evidence). Never reuses a past reading."""
    start = time.monotonic()
    evidence = {'hosts': {}}
    unavailable = 'pool-reading-unavailable'
    for machine in ('handheld', 'pc'):
        nonce = secrets.token_hex(16)
        sent = time.time()
        host_start = time.monotonic()
        try:
            raw = _read_admission_host(machine, nonce)
        except (OSError, ValueError, TypeError, RecursionError, subprocess.SubprocessError):
            raw = None
        received = time.time()
        elapsed = time.monotonic() - host_start
        if (0 <= elapsed <= _ADMISSION_ROUND_TRIP and
                abs((received - sent) - elapsed) <= _ADMISSION_CLOCK_MARGIN):
            sample = _checked_admission_observation(raw, nonce, sent, received)
        else:
            sample = None
        evidence['hosts'][machine] = sample
    now = time.time()
    elapsed = time.monotonic() - start
    day = datetime.fromtimestamp(now, _ADMISSION_TIMEZONE).date().isoformat()
    left, right = (evidence['hosts'][m] for m in ('handheld', 'pc'))
    if (not 0 <= elapsed <= _ADMISSION_DECISION_AGE or left is None or right is None
            or any(left[k] != right[k] for k in ('date', 'day_start_used', 'global_daily_cap', 'resets_at'))
            or left['date'] != day or left['resets_at'] <= now + _ADMISSION_CLOCK_MARGIN):
        return unavailable, evidence
    samples = [left, right]
    fresh, older = sorted(samples, key=lambda row: row['sample_at'], reverse=True)
    if (now - fresh['sample_at'] > _ADMISSION_SAMPLE_AGE or
            (abs(fresh['sample_at'] - older['sample_at']) <= 2 * _ADMISSION_CLOCK_MARGIN
             and fresh['used_percent'] != older['used_percent']) or
            fresh['used_percent'] < older['used_percent'] or
            fresh['used_percent'] < fresh['day_start_used']):
        return unavailable, evidence
    used, baseline, cap = (fresh[k] for k in ('used_percent', 'day_start_used', 'global_daily_cap'))
    spend = round(used - baseline, 10)
    evidence.update(used_percent=used, day_start_used=baseline, global_daily_cap=cap,
                    attributed_spend=spend, observed_at=fresh['sample_at'], resets_at=fresh['resets_at'])
    if spend >= cap or (stage == 'build' and day < '2026-11-19' and used >= 80):
        return 'pool-cap', evidence
    # There is no verified per-launch point-cost estimate. Reserve all unresolved
    # headroom for ready grades rather than guessing how much a build will take.
    if stage == 'build' and _PENDING_GRADES.get():
        return 'pending-grade-headroom', evidence
    return None, evidence


def pending_grade_launch(record):
    grade = record.get('work_orders', {}).get('grade')
    return (isinstance(grade, dict)
            and record.get('driver', 'conveyor') in ('windmill', 'conveyor')
            and record.get('state') in ('built', 'grading')
            and record.get('grade_follows') and not record.get('awaiting_five')
            and not grade.get('job')
            and not grade.get('void_reason')
            and ROUTE_ENABLED.get(record.get('machine'), True))


def _load_brief_preflight(source):
    # This text comes only from the checked-out sibling or the deployed payload.
    module = ModuleType('brief_preflight')
    exec(compile(source, 'brief_preflight.py', 'exec', dont_inherit=True), module.__dict__)
    return module


_BRIEF_PREFLIGHT_TEXT = BRIEF_PREFLIGHT_SOURCE.read_text(encoding='utf-8')
brief_preflight = _load_brief_preflight(_BRIEF_PREFLIGHT_TEXT)

# Keep the single uploaded driver self-contained; the same exact source runs
# in the controller and in the existing pinned lane payload for narrow ops.
CHIEF_INGEST_CODE = '"""Observe the staged chief charter through the existing conveyor cycle/remote route."""\nimport base64\nimport datetime\nimport hashlib\nimport json\nimport math\nimport os\nfrom pathlib import Path\nimport re\nimport stat\nimport time\n\nDRIVER = \'chief-stream\'\nHOMES = {\n    (\'pc\',\'seven\'):(\'/home/bazzite/chief\',\'pc\'),\n    (\'pc\',\'eight\'):(\'/home/bazzite/chief-eight\',\'eight\'),\n    (\'pc\',\'nine\'):(\'/home/bazzite/chief-nine\',\'nine\'),\n    (\'pc\',\'ten\'):(\'/home/bazzite/chief-ten\',\'ten\'),\n    (\'handheld\',\'seven\'):(\'/home/bazzite/chief-seven\',\'seven\'),\n    (\'handheld\',\'eight\'):(\'/home/bazzite/chief\',\'handheld\'),\n    (\'handheld\',\'nine\'):(\'/home/bazzite/chief-nine\',\'nine\'),\n    (\'handheld\',\'ten\'):(\'/home/bazzite/chief-ten\',\'ten\'),\n}\nRING_LOG = {\'pc\':\'/home/bazzite/.local/state/doorbell/ring.log\',\n            \'handheld\':\'/var/log/doorbell/ring.log\'}\nSTATES = {\'building\',\'built\',\'blocked\',\'accepted\',\'rejected\',\'cancelled\'}\nSETTLED = {\'accepted\',\'rejected\',\'cancelled\'}\nREPORT = re.compile(r\'CHIEF-REPORT[A-Za-z0-9_.-]*\\Z\')\nOPERATIVE = re.compile(r\'STREAM [^:\\r\\n]+: (COMPLETE|PARTIAL|BLOCKED)\\Z\')\nSLUG = re.compile(r\'[A-Za-z0-9_-]+\\Z\')\nLIMIT = 8 * 1024 * 1024\n\n\ndef _digest(obj):\n    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()\n\n\ndef _finite(value):\n    return type(value) in (float, int) and math.isfinite(value)\n\n\ndef _stream(home, value):\n    if type(value) is not str:\n        raise ValueError(\'invalid chief stream path\')\n    p = Path(value)\n    if str(p) != value or p.parent != Path(home) or not SLUG.fullmatch(p.name):\n        raise ValueError(\'invalid chief stream path\')\n    return p.name\n\n\ndef _report_path(home, stream, path):\n    if type(path) is not str:\n        raise ValueError(\'invalid chief report path\')\n    p = Path(path)\n    agy = home == HOMES[AGY_HOME][0]\n    valid_report = (AGY_STAMP.fullmatch(stream) and p.name == \'status.txt\'\n                    if agy else REPORT.fullmatch(p.name))\n    if str(p) != path or _stream(home, str(p.parent)) != stream or not valid_report:\n        raise ValueError(\'invalid chief report path\')\n    return path\n\n\ndef _read(path):\n    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)\n    with os.fdopen(fd, \'rb\') as f:\n        before = os.fstat(f.fileno())\n        if not stat.S_ISREG(before.st_mode):\n            raise ValueError(\'chief source is not regular\')\n        raw = f.read(LIMIT + 1)\n        after = os.fstat(f.fileno())\n    a, b, c = before, after, path.lstat()\n    if len(raw) > LIMIT or not (\n            (a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns) ==\n            (b.st_dev,b.st_ino,b.st_size,b.st_mtime_ns) ==\n            (c.st_dev,c.st_ino,c.st_size,c.st_mtime_ns)):\n        raise ValueError(\'chief source changed during read\')\n    return raw.decode(\'utf-8\'), [a.st_mtime_ns, a.st_size, hashlib.sha256(raw).hexdigest()]\n\n\ndef _matches_source_pin(path):\n    # Admit only the platform alias, never a redirect within a chief home\n    # or the watcher-log path. A prefix allows the same topology in fixtures.\n    try:\n        actual = path.resolve(strict=True)\n        if actual == path:\n            return True\n        for parent in path.parents:\n            if parent.name != \'home\' or path.relative_to(parent).parts[:1] != (\'bazzite\',):\n                continue\n            canonical = parent.parent / \'var\' / \'home\'\n            return (parent.is_symlink() and parent.resolve(strict=True) == canonical\n                    and actual == canonical / path.relative_to(parent))\n    except (OSError, RuntimeError):\n        pass\n    return False\n\n\ndef _collect_launch_rows(data, home, key, running, step):\n    """Project operative rows and return skipped line identities and the invalid-dir subset."""\n    if data and not data.endswith(b\'\\n\'):\n        raise ValueError(\'incomplete chief launches\')\n    required = (\'seat\',\'unit\',\'chief\',\'ts\',\'pool_at_launch\',\'model\',\'dir\')\n    allowed = (\'default\',\'read-only\',\'workspace-write\',\'danger-full-access\')\n    rows, skipped, invalid_dirs = [], [], []\n    seen, seen_sandboxes, diverted = {}, {}, {}\n    for number, line in enumerate(data.split(b\'\\n\')[:-1], 1):\n        if step is not None:\n            step()\n        line = line.removesuffix(b\'\\r\')\n        if not line:\n            continue\n        row = _bounded_json(line.decode(\'utf-8\'))\n        if type(row) is not dict or any(k not in row for k in required):\n            raise ValueError(\'invalid chief launch row\')\n        seat, ident, model = row[\'seat\'], row[\'unit\'], row[\'model\']\n        if (type(seat) is not int or seat < 1 or type(ident) is not str\n                or not re.fullmatch(r\'chief-\' + key + r\'-s\' + str(seat) + r\'-\\d{8}-\\d{6}\', ident)\n                or row[\'chief\'] != key or not _finite(row[\'ts\']) or not _finite(row[\'pool_at_launch\'])\n                or type(model) is not str or not re.fullmatch(r\'[A-Za-z0-9_.-]{1,80}\', model)):\n            raise ValueError(\'invalid chief launch row\')\n        path = row[\'dir\']\n        if type(path) is not str:\n            raise ValueError(\'invalid chief stream path\')\n        known = {k: row[k] for k in required}\n        if ident in seen and seen[ident] != known:\n            raise ValueError(\'conflicting chief launch identity\')\n        seen[ident] = known\n        has_sandbox = \'sandbox\' in row\n        if has_sandbox:\n            sandbox = row[\'sandbox\']\n            if sandbox not in allowed:\n                raise ValueError(\'invalid chief launch model or sandbox\')\n            if ident in seen_sandboxes and seen_sandboxes[ident] != sandbox:\n                raise ValueError(\'conflicting chief launch identity\')\n            seen_sandboxes[ident] = sandbox\n        invalid_dir = False\n        try:\n            _stream(home, path)\n        except ValueError:\n            invalid_dir = True\n        if invalid_dir or not has_sandbox:\n            diverted[ident] = known\n            skipped.append(number)\n            if invalid_dir:\n                invalid_dirs.append(number)\n            continue\n        rows.append({**known, \'sandbox\': sandbox})\n    if diverted:\n        if type(running) is not list:\n            raise ValueError(\'invalid chief running entries\')\n        for row in running:\n            if type(row) is not dict or type(row.get(\'unit\')) is not str:\n                raise ValueError(\'invalid chief running entry\')\n            skipped_peer = diverted.get(row[\'unit\'])\n            if skipped_peer is not None and (row.get(\'dir\') != skipped_peer[\'dir\']\n                                             or type(row.get(\'seat\')) is not int\n                                             or row[\'seat\'] != skipped_peer[\'seat\']):\n                raise ValueError(\'unbound chief launch/running identity\')\n            if skipped_peer is not None:\n                # Diverting a launch does not classify its running state as historical.\n                _stream(home, row[\'dir\'])\n    return rows, skipped, invalid_dirs\n\n\ndef _collect_report_line(raw):\n    """Only an existing cleanly decoded, non-operative first line is skippable."""\n    if not raw:\n        raise ValueError(\'empty chief report\')\n    first = raw.split(b\'\\n\', 1)[0].removesuffix(b\'\\r\').decode(\'utf-8\')\n    match = OPERATIVE.fullmatch(first)\n    return None if match is None else match[1]\n\n\ndef _read_home(home, key):\n    path = Path(home)\n    if not _matches_source_pin(path) or not path.is_dir():\n        raise ValueError(\'unavailable chief home\')\n    state, state_mark = _read(path / (\'state-\' + key + \'.json\'))\n    launches, launches_mark = _read(path / \'launches.jsonl\')\n    state_doc = json.loads(state)\n    running = state_doc.get(\'running\') if type(state_doc) is dict else None\n    rows, skipped_launches, invalid_dirs = _collect_launch_rows(launches.encode(\'utf-8\'), home, key, running, None)\n    skipped_reports = []\n    result = {\'state\': state_doc, \'state_mark\': state_mark,\n              \'launches\': rows, \'launches_mark\': launches_mark, \'reports\': []}\n    for item in sorted(path.iterdir()):\n        if not SLUG.fullmatch(item.name):\n            continue\n        if item.is_symlink() or not item.is_dir():\n            continue\n        for report in sorted(item.iterdir()):\n            if not REPORT.fullmatch(report.name):\n                continue\n            raw, mark = _read(report)\n            status = _collect_report_line(raw.encode(\'utf-8\'))\n            if status is None:\n                skipped_reports.append(str(report))\n            else:\n                result[\'reports\'].append({\'path\': str(report), \'mark\': mark, \'status\': status})\n    result[\'reports\'].sort(key=lambda report: report[\'path\'])\n    if skipped_reports or skipped_launches:\n        result[\'skipped\'] = {\'reports\': sorted(skipped_reports), \'launches\': skipped_launches}\n        if invalid_dirs:\n            result[\'skipped\'][\'launches_invalid_dir\'] = invalid_dirs\n    return result\n\n\ndef _line(machine, path, epoch_ms):\n    if machine not in RING_LOG or type(epoch_ms) is not int or epoch_ms < 0:\n        raise ValueError(\'invalid ring identity\')\n    wall = datetime.datetime.fromtimestamp(epoch_ms//1000, datetime.timezone.utc).strftime(\'%H:%M:%S\')\n    return f\'{epoch_ms//1000}.{epoch_ms%1000:03d} {wall} RING {machine} file {path}\\n\'\n\n\ndef _append_once(path, line):\n    # One conveyor writer under drive.lock. Reading for exact identity handles an\n    # ack lost after append; this is not a protocol change to the live watcher.\n    checked = Path(path)\n    if not _matches_source_pin(checked) or not checked.is_file():\n        raise ValueError(\'unavailable watcher log\')\n    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK)\n    with os.fdopen(fd, \'a+\', buffering=1, encoding=\'utf-8\') as f:\n        opened = os.fstat(f.fileno())\n        if not stat.S_ISREG(opened.st_mode):\n            raise ValueError(\'watcher log is not a regular file\')\n        f.seek(0)\n        if not any(row == line for row in f):\n            f.write(line)\n            f.flush()\n            os.fsync(f.fileno())\n        named = checked.lstat()\n        if (opened.st_dev, opened.st_ino) != (named.st_dev, named.st_ino):\n            raise ValueError(\'watcher log rotated during append\')\n\n\ndef lane_operation(c):\n    if c.get("bounded") is True:\n        return bounded_lane_operation(c)\n    """The caller sends only a named op, pinned machine/chief, and validated identity."""\n    machine, chief = c.get(\'machine\'), c.get(\'chief\')\n    if (machine, chief) not in HOMES:\n        raise ValueError(\'unknown chief home\')\n    home, key = HOMES[machine, chief]\n    op = c.get(\'op\')\n    try:\n        if op == \'chief-stream-read\' and set(c) == {\'op\',\'machine\',\'chief\'}:\n            if (machine, chief) == AGY_HOME:\n                return {\'snapshot\': _agy_read_home(home, RING_LOG[machine])}\n            return {\'snapshot\': _read_home(home, key)}\n        if op == \'chief-stream-ring\' and set(c) == {\'op\',\'machine\',\'chief\',\'stream\',\'path\',\'epoch_ms\'}:\n            path = _report_path(home, c[\'stream\'], c[\'path\'])\n            _append_once(RING_LOG[machine], _line(machine, path, c[\'epoch_ms\']))\n            return {\'appended\': True}\n    except (OSError, ValueError, TypeError, OverflowError, RecursionError):\n        return {\'unavailable\': True}\n    raise ValueError(\'invalid chief ingest operation\')\n\n\ndef _rows(raw, home, key):\n    def mark(value):\n        return (type(value) is list and len(value) == 3 and\n                all(type(x) is int and x >= 0 for x in value[:2]) and\n                isinstance(value[2], str) and bool(re.fullmatch(\'[0-9a-f]{64}\', value[2])))\n    def unit(x):\n        if (type(x[\'seat\']) is not int or x[\'seat\'] < 1 or type(x[\'unit\']) is not str or\n                not re.fullmatch(r\'chief-\' + key + r\'-s\' + str(x[\'seat\']) + r\'-\\d{8}-\\d{6}\', x[\'unit\'])):\n            raise ValueError(\'invalid chief unit\')\n        return x[\'unit\']\n    state = raw[\'state\']\n    if not all(mark(raw[k]) for k in (\'state_mark\', \'launches_mark\')):\n        raise ValueError(\'invalid source watermark\')\n    posture = {k: state[k] for k in (\'last_reading\',\'attributed\')}\n    if any(not _finite(v) or v < 0 for v in posture.values()):\n        raise ValueError(\'invalid chief posture\')\n    if any(type(rows) is not list for rows in (state[\'running\'],raw[\'launches\'],raw[\'reports\'])):\n        raise ValueError(\'invalid chief rows\')\n    running, launches, reports = {}, {}, {}\n    for x in state[\'running\']:\n        ident = unit(x)\n        if ident in running or not _finite(x[\'reading_at_launch\']):\n            raise ValueError(\'invalid running entry\')\n        running[ident] = {\'stream\': _stream(home, x[\'dir\']), \'unit\': ident, \'seat\': x[\'seat\'],\n                          \'reading_at_launch\': x[\'reading_at_launch\']}\n    for x in raw[\'launches\']:\n        ident = unit(x)\n        if x[\'chief\'] != key or not _finite(x[\'ts\']) or not _finite(x[\'pool_at_launch\']):\n            raise ValueError(\'invalid chief launch row\')\n        sandbox, model = x[\'sandbox\'], x[\'model\']\n        if (sandbox not in (\'default\',\'read-only\',\'workspace-write\',\'danger-full-access\')\n                or type(model) is not str or not re.fullmatch(r\'[A-Za-z0-9_.-]{1,80}\', model)):\n            raise ValueError(\'invalid chief launch model or sandbox\')\n        row = dict(stream=_stream(home, x[\'dir\']), unit=ident, seat=x[\'seat\'], ts=x[\'ts\'],\n                   pool_at_launch=x[\'pool_at_launch\'], sandbox=sandbox, model=model)\n        if ident in launches and launches[ident] != row:\n            raise ValueError(\'conflicting chief launch identity\')\n        launches[ident] = row\n    for ident in running.keys() & launches.keys():\n        if any(running[ident][k] != launches[ident][k] for k in (\'stream\',\'seat\')):\n            raise ValueError(\'unbound chief launch/running identity\')\n    for x in raw[\'reports\']:\n        p = Path(x[\'path\'])\n        stream = _stream(home, str(p.parent))\n        _report_path(home, stream, x[\'path\'])\n        if str(p) in reports or not mark(x[\'mark\']) or x[\'status\'] not in (\'COMPLETE\',\'PARTIAL\',\'BLOCKED\'):\n            raise ValueError(\'invalid chief report\')\n        reports[str(p)] = dict(stream=stream, mark=x[\'mark\'], status=x[\'status\'])\n    return dict(running=running, launches=launches, reports=reports, posture=posture,\n                state_mark=raw[\'state_mark\'], launches_mark=raw[\'launches_mark\'])\n\n\ndef _id(chief, stream):\n    pid = f\'chief-stream-{chief}-{stream}\'\n    if len(pid) > 80:\n        raise ValueError(\'chief stream id too long\')\n    return pid\n\n\ndef validate_record(p):\n    machine, chief = p[\'machine\'], p[\'chief\']\n    home, _ = HOMES[machine, chief]\n    stream = _stream(home, p[\'work_dir\'])\n    if (p[\'driver\'] != DRIVER or p[\'package_id\'] != _id(chief, stream) or\n            p[\'family\'] != \'codex\' or p[\'state\'] not in STATES or\n            any(key in p for key in (\'work_orders\',\'work_order_pin\',\'deliverable_manifest\',\n                                    \'deliverable_manifest_sha256\',\'seat_pool\'))):\n        raise ValueError(\'invalid observe-only chief stream\')\n    if \'chief_report\' in p:\n        _report_path(home, stream, p[\'chief_report\'])\n\n\ndef _ring_epoch(p, path, clock):\n    stamp = int(clock() * 1000)\n    for ev in p.get(\'events\', []):\n        ring = ev.get(\'evidence\', {}).get(\'chief_ring\', {})\n        if ring.get(\'path\') == path:\n            stamp = max(stamp, ring[\'epoch_ms\'] + 1)\n    _line(p[\'machine\'], path, stamp)\n    return stamp\n\n\ndef _emit(p, event, state, name, source, **evidence):\n    events = p.get(\'events\', [])\n    if any(item.get(\'evidence\', {}).get(\'chief_source\') == source for item in events):\n        return\n    home, _ = HOMES[p[\'machine\'], p[\'chief\']]\n    event(p, state, name, chief_source=source, chief=p[\'chief\'], home=home,\n          stream_dir=p[\'work_dir\'], **evidence)\n\n\ndef _ring_request(p, path, clock):\n    home, _ = HOMES[p[\'machine\'], p[\'chief\']]\n    return {\'op\':\'chief-stream-ring\', \'machine\':p[\'machine\'], \'chief\':p[\'chief\'],\n            \'stream\':_stream(home, p[\'work_dir\']), \'path\':path,\n            \'epoch_ms\':_ring_epoch(p, path, clock)}\n\n\ndef close_event(p, event, remote, state, operator_name, **evidence):\n    """Called only by the existing operator settle path under drive.lock."""\n    # ops has prepared settled fields but has not written the new state yet.\n    validate_record(p)\n    if state not in SETTLED or p[\'state\'] in SETTLED or \'chief_report\' not in p:\n        raise ValueError(\'chief stream settlement requires a tracked chief report\')\n    ring = _ring_request(p, p[\'chief_report\'], time.time)\n    if p.get(\'chief_observation_policy\'):\n        # Capture original log identity before any append-capable call. If it\n        # cannot be qualified, settlement remains valid and the ring is held.\n        identity = None\n        try:\n            answer = remote({**ring, \'bounded\': True, \'phase\': \'identify\'})\n            seen = answer.get(\'identity\')\n            if _ring_identity(seen):\n                identity = seen\n        except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError):\n            pass\n        event(p, state, operator_name, **evidence, chief_ring=ring, chief_ring_log=identity,\n              chief=p[\'chief\'], stream_dir=p[\'work_dir\'], chief_report=p[\'chief_report\'])\n        if identity is not None:\n            try:\n                _controller_admit_close(p, p[\'events\'][-1])\n                remote({**ring, \'bounded\': True, \'phase\': \'append\', \'identity\': identity})\n            except Exception:\n                pass\n        return\n    event(p, state, operator_name, **evidence, chief_ring=ring,\n          chief=p[\'chief\'], stream_dir=p[\'work_dir\'], chief_report=p[\'chief_report\'])\n    # The source record already contains the durable outbox. A failed append\n    # cannot roll back operator settlement, and cycle retries the exact same id.\n    try:\n        remote(ring)\n    except Exception:\n        pass\n\n\ndef _verified_ring(p, ring):\n    # Runtime evidence has no work-order pin; it may not select any other op.\n    validate_record(p)\n    home, _ = HOMES[p[\'machine\'], p[\'chief\']]\n    stream = _stream(home, p[\'work_dir\'])\n    path = _report_path(home, stream, ring[\'path\'])\n    stamp = ring[\'epoch_ms\']\n    _line(p[\'machine\'], path, stamp)\n    expected = {\'op\':\'chief-stream-ring\', \'machine\':p[\'machine\'], \'chief\':p[\'chief\'],\n                \'stream\':stream, \'path\':path, \'epoch_ms\':stamp}\n    if ring != expected:\n        raise ValueError(\'unbound persisted ring\')\n    return expected\n\n\ndef _apply(machine, chief, old, new, indexed, event, now):\n    home, _ = HOMES[machine, chief]\n    historical = old is None\n    old = old or {\'running\':{},\'launches\':{},\'reports\':{},\'posture\':{}}\n    if any(new[\'launches\'].get(unit) != row for unit, row in old[\'launches\'].items()):\n        raise ValueError(\'chief launch history changed\')\n    known = {row[\'stream\'] for k in (\'running\',\'launches\',\'reports\') for row in new[k].values()}\n    known.update(row[\'stream\'] for row in old[\'running\'].values())\n    # Fail before touching anything in this home on collision or equivocation.\n    for stream in known:\n        pid = _id(chief, stream)\n        p = indexed.get(pid)\n        if p and (p.get(\'driver\'),p.get(\'machine\'),p.get(\'chief\'),p.get(\'work_dir\')) != (\n                DRIVER,machine,chief,str(Path(home)/stream)):\n            raise ValueError(\'chief stream id collision\')\n        candidates = [r for r in new[\'reports\'].values() if r[\'stream\'] == stream]\n        if candidates:\n            latest_mtime = max(r[\'mark\'][0] for r in candidates)\n            newest = {r[\'status\'] for r in candidates if r[\'mark\'][0] == latest_mtime}\n            if len(newest) != 1:\n                raise ValueError(\'ambiguous newest chief report\')\n    for stream in sorted(known):\n        pid = _id(chief, stream)\n        p = indexed.get(pid)\n        if p is None:\n            p = dict(package_id=pid, driver=DRIVER, family=\'codex\', machine=machine,\n                     chief=chief, work_dir=str(Path(home)/stream))\n            indexed[pid] = p\n        active = {u:r for u,r in new[\'running\'].items() if r[\'stream\'] == stream}\n        before = {u:r for u,r in old[\'running\'].items() if r[\'stream\'] == stream}\n        arrivals = [new[\'launches\'][u] for u in sorted(new[\'launches\'].keys() - old[\'launches\'].keys())\n                    if new[\'launches\'][u][\'stream\'] == stream]\n        projection = [arrivals, active, before,\n                      new[\'posture\'], new[\'state_mark\'], new[\'launches_mark\']]\n        if (p.get(\'state\') is None or arrivals or active != before or\n                (active and old[\'posture\'] != new[\'posture\'])):\n            name = (\'chief-stream-running\' if active\n                    else \'chief-stream-running-ended\' if before\n                    else \'chief-stream-launch-observed\')\n            if name == \'chief-stream-launch-observed\' and not arrivals:\n                name = \'chief-stream-discovered\'\n            _emit(p, event, p.get(\'state\', \'building\'), name, _digest([\'activity\',stream,projection]),\n                  pool_posture=new[\'posture\'], launches=arrivals, running=list(active.values()),\n                  ended=sorted(before.keys() - active.keys()))\n        candidates = sorted(((r[\'mark\'][0], path, r) for path,r in new[\'reports\'].items()\n                             if r[\'stream\'] == stream), key=lambda row: row[:2])\n        # Each changed source produces an observation. Older reports remain\n        # evidence only and cannot override the newest operative report.\n        for _, path, report in candidates:\n            if old[\'reports\'].get(path) == report:\n                continue\n            current = path == candidates[-1][1] and p[\'state\'] not in SETTLED\n            status = report[\'status\']\n            state = (\'blocked\' if status == \'BLOCKED\' else \'built\') if current else p[\'state\']\n            token = _digest([\'report\',path,report])\n            if any(ev.get(\'evidence\', {}).get(\'chief_source\') == token for ev in p.get(\'events\', [])):\n                continue\n            evidence = dict(chief_report=path, report_status=status, report_mark=report[\'mark\'],\n                            pool_posture=new[\'posture\'], operative=current)\n            if current:\n                p[\'chief_report\'] = path\n                p[\'awaiting_five\'] = True\n                # The driver\'s watcher already rang for this finish.\n                if not historical and (machine, chief) != AGY_HOME:\n                    evidence[\'chief_ring\'] = _ring_request(p, path, now)\n            name = (\'chief-stream-blocked\' if state == \'blocked\' else \'chief-stream-finished\'\n                    ) if current else \'chief-stream-report-observed\'\n            _emit(p, event, state, name, token, **evidence)\n\n\ndef ingest(root, packages, errors, event, remote, atomic, now=time.time):\n    """One pass under the cycle lock; failures are per-home and do not affect driving."""\n    watermark = root / \'chief-ingest.json\'\n    if watermark.exists():\n        try:\n            saved = json.loads(watermark.read_text(encoding=\'utf-8\'))\n            homes, acked = saved[\'homes\'], saved[\'ring_ack\']\n            if type(homes) is not dict or type(acked) is not dict:\n                raise ValueError(\'invalid ingest watermark\')\n        except (OSError, ValueError, KeyError, TypeError, RecursionError):\n            errors[\'chief-ingest\'] = \'chief ingest watermark unavailable\'\n            return\n    else:\n        homes, acked = {}, {}\n    indexed = {p[\'package_id\']:p for p in packages}\n    for machine, chief in HOMES:\n        if (machine, chief) == AGY_HOME:\n            continue\n        home, key = HOMES[machine, chief]\n        label = machine + \'/\' + chief\n        try:\n            res = remote({\'op\':\'chief-stream-read\',\'machine\':machine,\'chief\':chief})\n            snapshot = _rows(res[\'snapshot\'], home, key)\n            _apply(machine, chief, homes.get(label), snapshot, indexed, event, now)\n            homes[label] = snapshot\n        except Exception:\n            errors[\'chief-\' + label] = \'chief home unavailable or unverifiable\'\n    for p in indexed.values():\n        if p.get(\'driver\') != DRIVER or \'events\' not in p:\n            continue\n        for ev in p[\'events\']:\n            ring = ev.get(\'evidence\', {}).get(\'chief_ring\')\n            if ring is None or ev[\'event_id\'] in acked:\n                continue\n            try:\n                if remote(_verified_ring(p, ring)).get(\'appended\') is not True:\n                    raise ValueError(\'ring append not acknowledged\')\n                acked[ev[\'event_id\']] = True\n            except Exception:\n                errors[\'ring-\' + ev[\'event_id\']] = \'chief ring append unavailable; retry same identity\'\n    packages[:] = [p for p in indexed.values() if p.get(\'driver\') != DRIVER or \'events\' in p]\n    try:\n        atomic(watermark, {\'homes\':homes, \'ring_ack\':acked})\n    except OSError:\n        errors[\'chief-ingest\'] = \'chief ingest watermark could not be persisted\'\n\n# Enabled profiles use these bounds; the legacy direct helpers remain intact.\n_SOURCE_SECONDS = 2\n_SOURCE_ENTRIES = 2048\n_SOURCE_BYTES = 8 * 1024 * 1024\n_RING_BYTES = 8 * 1024 * 1024\n_RING_ROWS = 100000\n\n\nclass _SourceBudget:\n    def __init__(self):\n        self.end = time.monotonic() + _SOURCE_SECONDS\n        self.entries = _SOURCE_ENTRIES\n        self.remaining = _SOURCE_BYTES\n\n    def step(self):\n        self.entries -= 1\n        if self.entries < 0 or time.monotonic() >= self.end:\n            raise ValueError(\'chief source budget exceeded\')\n\n    def take(self, size):\n        self.step()\n        self.remaining -= size\n        if size < 0 or self.remaining < 0:\n            raise ValueError(\'chief source byte budget exceeded\')\n\n\ndef _fingerprint(info):\n    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns\n\n\ndef _object_no_duplicates(pairs):\n    out = {}\n    for key, value in pairs:\n        if key in out:\n            raise ValueError(\'duplicate observation field\')\n        out[key] = value\n    return out\n\n\ndef _bounded_json(data):\n    def refuse(_):\n        raise ValueError(\'nonfinite observation value\')\n    return json.loads(data, object_pairs_hook=_object_no_duplicates, parse_constant=refuse)\n\n\ndef _bounded_source_at(parent, name, budget):\n    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC\n    with os.fdopen(os.open(name, flags, dir_fd=parent), \'rb\') as stream:\n        before = os.fstat(stream.fileno())\n        if not stat.S_ISREG(before.st_mode):\n            raise ValueError(\'chief source not regular\')\n        budget.take(before.st_size)\n        raw = stream.read(before.st_size + 1)\n        after = os.fstat(stream.fileno())\n    named = os.stat(name, dir_fd=parent, follow_symlinks=False)\n    if (len(raw) != before.st_size or _fingerprint(before) != _fingerprint(after)\n            or _fingerprint(before) != _fingerprint(named)):\n        raise ValueError(\'chief source changed\')\n    budget.step()\n    return raw, [before.st_mtime_ns, before.st_size, hashlib.sha256(raw).hexdigest()], _fingerprint(before)\n\n\ndef _bounded_read_home(home, key):\n    if (home, key) == HOMES[AGY_HOME]:\n        return _agy_read_home(home, RING_LOG[AGY_HOME[0]])\n    budget = _SourceBudget()\n    path = Path(home)\n    if not _matches_source_pin(path):\n        raise ValueError(\'chief home is not pinned\')\n    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK\n    root = os.open(path, dir_flags)\n    observations = []\n    try:\n        root_mark = _fingerprint(os.fstat(root))\n        state_name, launches_name = \'state-\' + key + \'.json\', \'launches.jsonl\'\n        state_bytes, state_mark, state_identity = _bounded_source_at(root, state_name, budget)\n        launch_bytes, launches_mark, launch_identity = _bounded_source_at(root, launches_name, budget)\n        state = _bounded_json(state_bytes)\n        if type(state[\'running\']) is not list:\n            raise ValueError(\'invalid chief running entries\')\n        lean_running = []\n        for row in state[\'running\']:\n            budget.step()\n            lean_running.append({name: row[name] for name in (\'seat\',\'unit\',\'dir\',\'reading_at_launch\')})\n        launches, skipped_launches, invalid_dirs = _collect_launch_rows(launch_bytes, home, key, lean_running, budget.step)\n        reports, skipped_reports = [], []\n        with os.scandir(root) as listing:\n            for entry in listing:\n                budget.step()\n                if not SLUG.fullmatch(entry.name) or not entry.is_dir(follow_symlinks=False):\n                    continue\n                stream = os.open(entry.name, dir_flags, dir_fd=root)\n                try:\n                    stream_mark = _fingerprint(os.fstat(stream))\n                    observed = []\n                    with os.scandir(stream) as children:\n                        for child in children:\n                            budget.step()\n                            if not REPORT.fullmatch(child.name):\n                                continue\n                            raw, mark, identity = _bounded_source_at(stream, child.name, budget)\n                            status = _collect_report_line(raw)\n                            report_path = str(path / entry.name / child.name)\n                            if status is None:\n                                skipped_reports.append(report_path)\n                            else:\n                                reports.append({\'path\': report_path, \'mark\': mark, \'status\': status})\n                            # Even skipped files must survive the same identity recheck.\n                            observed.append((child.name, identity))\n                    observations.append((entry.name, stream_mark, observed))\n                finally:\n                    os.close(stream)\n        for stream_name, stream_mark, observed in observations:\n            budget.step()\n            stream = os.open(stream_name, dir_flags, dir_fd=root)\n            try:\n                if _fingerprint(os.fstat(stream)) != stream_mark:\n                    raise ValueError(\'chief stream changed\')\n                for file_name, stamp in observed:\n                    budget.step()\n                    if _fingerprint(os.stat(file_name, dir_fd=stream, follow_symlinks=False)) != stamp:\n                        raise ValueError(\'chief report changed\')\n            finally:\n                os.close(stream)\n        for name, stamp in ((state_name,state_identity),(launches_name,launch_identity)):\n            if _fingerprint(os.stat(name, dir_fd=root, follow_symlinks=False)) != stamp:\n                raise ValueError(\'chief source changed\')\n        if (_fingerprint(os.fstat(root)) != root_mark or\n                _fingerprint(path.lstat()) != root_mark):\n            raise ValueError(\'chief home changed\')\n        result = {\'state\': {\'attributed\':state[\'attributed\'], \'last_reading\':state[\'last_reading\'],\n                            \'running\':lean_running},\n                  \'state_mark\':state_mark, \'launches\':launches, \'launches_mark\':launches_mark,\n                  \'reports\':sorted(reports, key=lambda report: report[\'path\'])}\n        _rows(result, home, key)\n        if skipped_reports or skipped_launches:\n            result[\'skipped\'] = {\'reports\': sorted(skipped_reports), \'launches\': skipped_launches}\n            if invalid_dirs:\n                result[\'skipped\'][\'launches_invalid_dir\'] = invalid_dirs\n        if len(json.dumps(result, ensure_ascii=True, allow_nan=False).encode(\'ascii\')) > _SOURCE_BYTES:\n            raise ValueError(\'chief snapshot output too large\')\n        budget.step()\n        return result\n    finally:\n        os.close(root)\n\n\ndef _ring_identity(value):\n    return (type(value) is list and len(value) == 4\n            and all(type(x) is int and 0 <= x < 2**128 for x in value[:3])\n            and value[1] > 0 and value[2] <= _RING_BYTES\n            and type(value[3]) is str and re.fullmatch(\'[0-9a-f]{64}\', value[3]))\n\n\ndef _bounded_ring(path, line, phase, identity=None):\n    """Never append on a different log generation or unproven original prefix."""\n    checked = Path(path)\n    if not _matches_source_pin(checked):\n        raise ValueError(\'watcher log is not pinned\')\n    deadline = time.monotonic() + _SOURCE_SECONDS\n    mode = os.O_RDONLY if phase == \'identify\' else os.O_RDWR | os.O_APPEND\n    flags = mode | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC\n    payload = line.encode(\'utf-8\')\n    with os.fdopen(os.open(checked, flags), \'rb\', buffering=0) as stream:\n        opened = os.fstat(stream.fileno())\n        pair = [opened.st_dev, opened.st_ino]\n        if not stat.S_ISREG(opened.st_mode) or opened.st_size > _RING_BYTES:\n            raise ValueError(\'watcher log is not a bounded regular file\')\n        if phase == \'append\' and (not _ring_identity(identity) or identity[:2] != pair\n                                    or opened.st_size < identity[2]):\n            raise ValueError(\'watcher log generation changed\')\n        # Read exactly the bounded prefix: a concurrent append is not a reason\n        # to scan beyond the original verified size or duplicate a known line.\n        raw = stream.read(opened.st_size)\n        if (len(raw) != opened.st_size or raw.count(b\'\\n\') > _RING_ROWS\n                or (raw and not raw.endswith(b\'\\n\'))\n                or _fingerprint(os.fstat(stream.fileno())) != _fingerprint(opened)\n                or _fingerprint(checked.lstat()) != _fingerprint(opened)\n                or time.monotonic() >= deadline):\n            raise ValueError(\'watcher log changed during scan\')\n        if phase == \'identify\':\n            return pair + [len(raw), hashlib.sha256(raw).hexdigest()]\n        if hashlib.sha256(raw[:identity[2]]).hexdigest() != identity[3]:\n            raise ValueError(\'watcher log original prefix changed\')\n        if payload not in raw.splitlines(keepends=True):\n            if len(raw) + len(payload) > _RING_BYTES or raw.count(b\'\\n\') >= _RING_ROWS:\n                raise ValueError(\'watcher log append exceeds bounds\')\n            if os.write(stream.fileno(), payload) != len(payload):\n                raise OSError(\'short watcher append\')\n            os.fsync(stream.fileno())\n        named = checked.lstat()\n        after = os.fstat(stream.fileno())\n        if ([named.st_dev, named.st_ino] != pair or [after.st_dev, after.st_ino] != pair\n                or after.st_size > _RING_BYTES or after.st_size < opened.st_size\n                or time.monotonic() >= deadline):\n            raise ValueError(\'watcher log changed during append\')\n        return True\n\n\ndef bounded_lane_operation(c):\n    machine, chief = c.get(\'machine\'), c.get(\'chief\')\n    if type(machine) is not str or type(chief) is not str or (machine, chief) not in HOMES:\n        return {\'unavailable\': True}\n    home, key = HOMES[machine, chief]\n    try:\n        if c.get(\'bounded\') is not True:\n            return {\'unavailable\': True}\n        if c.get(\'op\') == \'chief-stream-read\' and set(c) == {\'op\',\'machine\',\'chief\',\'bounded\'}:\n            return {\'snapshot\': _bounded_read_home(home, key)}\n        if c.get(\'op\') == \'chief-stream-read\' and set(c) == {\'op\',\'machine\',\'chief\',\'bounded\',\'page\'}:\n            page = c[\'page\']\n            if (type(page) is not int or not 0 <= page < 16):\n                raise ValueError(\'invalid source continuation\')\n            snapshot = _bounded_read_home(home, key)\n            raw = json.dumps(snapshot, sort_keys=True, separators=(\',\', \':\'), allow_nan=False).encode()\n            width = 65536\n            start = page * width\n            if len(raw) > width * 16 or start >= len(raw):\n                raise ValueError(\'source continuation exceeds hard bound\')\n            return {\'page\': page, \'total\': len(raw), \'sha256\': hashlib.sha256(raw).hexdigest(),\n                    \'data\': base64.b64encode(raw[start:start + width]).decode(\'ascii\')}\n        if c.get(\'op\') == \'chief-stream-ring\':\n            expected = {\'op\',\'machine\',\'chief\',\'stream\',\'path\',\'epoch_ms\',\'bounded\',\'phase\'}\n            phase = c.get(\'phase\')\n            if ((phase == \'identify\' and set(c) == expected) or\n                    (phase == \'append\' and set(c) == expected | {\'identity\'})):\n                path = _report_path(home, c[\'stream\'], c[\'path\'])\n                line = _line(machine, path, c[\'epoch_ms\'])\n                result = _bounded_ring(RING_LOG[machine], line, phase, c.get(\'identity\'))\n                return {\'identity\':result} if phase == \'identify\' else {\'appended\':result}\n    except (OSError, ValueError, KeyError, IndexError, AttributeError, TypeError, OverflowError, RecursionError):\n        pass\n    return {\'unavailable\': True}\n'
CHIEF_INGEST_CODE += r'''
AGY_HOME = ('pc', 'seven-gemini')
HOMES[AGY_HOME] = ('/home/bazzite/agy-jobs', 'seven-gemini')
AGY_STAMP = re.compile(r'[0-9]{8}-[0-9]{6}-[0-9]+\Z')
_AGY_CARRIERS = ('status.txt', 'brief.md', 'inbox.txt', 'result.txt', 'rules.md',
                 'transcript.txt', 'usage.txt', 'usage-before.txt', 'usage-after.txt')
_AGY_STATUS = re.compile(
    r'STATUS (OK|FAIL) job=(\S+) model=([^\r\n]+?) '
    r'effort=(low|medium|high|xhigh|max) secs=[0-9]+ rc=([0-9]+) session=agy'
    r'(?: reason=[^\r\n]+)?\n\Z')
_AGY_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
_AGY_EMPTY_MARK = [0, 0, hashlib.sha256(b'').hexdigest()]


def _agy_ring_stamps(home, ring_path):
    path = Path(ring_path)
    if not _matches_source_pin(path):
        raise ValueError('agy finish log is not pinned')
    prefix = re.escape(os.fsencode(home))
    pattern = re.compile(
        rb'^[0-9]+\.[0-9]{3} [0-9]{2}:[0-9]{2}:[0-9]{2} RING pc file ' + prefix
        + rb'/([0-9]{8}-[0-9]{6}-[0-9]+)/status\.txt(?: \(found on add\))?$', re.MULTILINE)
    parent = os.open(path.parent, _AGY_DIR_FLAGS)
    try:
        finished = set()
        for name in (path.name, path.name + '.1'):
            budget = _SourceBudget()
            budget.remaining = _RING_BYTES
            try:
                raw, _, _ = _bounded_source_at(parent, name, budget)
            except FileNotFoundError:
                if name == path.name:
                    raise
                continue
            if raw.count(b'\n') > _RING_ROWS or (raw and not raw.endswith(b'\n')):
                raise ValueError('invalid agy finish log')
            finished.update(match.decode('ascii') for match in pattern.findall(raw))
        return finished
    finally:
        os.close(parent)

def _agy_job_at(root, stamp, home, budget):
    if not AGY_STAMP.fullmatch(stamp):
        raise ValueError('invalid agy job stamp')
    job = os.open(stamp, _AGY_DIR_FLAGS, dir_fd=root)
    try:
        before = _fingerprint(os.fstat(job))
        contents, marks, identities = {}, {}, {}
        for name in _AGY_CARRIERS:
            try:
                os.stat(name, dir_fd=job, follow_symlinks=False)
            except FileNotFoundError:
                if name == 'status.txt':
                    return None
                continue
            raw, _, identity = _bounded_source_at(job, name, budget)
            contents[name] = raw.decode('utf-8')
            if '\x00' in contents[name]:
                raise ValueError('invalid agy text carrier')
            # Receipt proofs survive copies that preserve bytes but lose ns mtimes.
            marks[name] = [0, len(raw), hashlib.sha256(raw).hexdigest()]
            identities[name] = identity
        status = _AGY_STATUS.fullmatch(contents['status.txt'])
        if not status or status[2] != str(Path(home) / stamp):
            raise ValueError('invalid agy status carrier')
        if status[1] == 'OK' and (status[5] != '0' or not contents.get('result.txt')):
            raise ValueError('agy success requires a result')
        if (any(_fingerprint(os.stat(name, dir_fd=job, follow_symlinks=False)) != identity
                for name, identity in identities.items())
                or _fingerprint(os.fstat(job)) != before
                or _fingerprint(os.stat(stamp, dir_fd=root, follow_symlinks=False)) != before):
            raise ValueError('agy job changed during read')
        return {'path': str(Path(home) / stamp / 'status.txt'),
                'status': 'COMPLETE' if status[1] == 'OK' else 'PARTIAL',
                'mark': marks['status.txt'], 'carriers': marks}
    finally:
        os.close(job)


def _agy_read_home(home, ring_path):
    path = Path(home)
    if not _matches_source_pin(path):
        raise ValueError('agy home is not pinned')
    budget = _SourceBudget()
    root = os.open(path, _AGY_DIR_FLAGS)
    try:
        before = _fingerprint(os.fstat(root))
        finished = _agy_ring_stamps(home, ring_path)
        reports = []
        with os.scandir(root) as jobs:
            for entry in jobs:
                budget.step()
                if entry.name in finished:
                    report = _agy_job_at(root, entry.name, home, budget)
                    if report is not None:
                        reports.append(report)
        if _fingerprint(path.lstat()) != before:
            raise ValueError('agy home changed during read')
        return {'reports': sorted(reports, key=lambda row: row['path'])}
    finally:
        os.close(root)


def _agy_rows(raw, home, key):
    if type(raw) is not dict or set(raw) != {'reports'} or type(raw['reports']) is not list:
        raise ValueError('invalid agy snapshot')
    for row in raw['reports']:
        if type(row) is not dict or set(row) != {'path', 'mark', 'status', 'carriers'}:
            raise ValueError('invalid agy report')
        carriers = row['carriers']
        if (row['status'] not in ('COMPLETE', 'PARTIAL') or type(carriers) is not dict
                or set(carriers) - set(_AGY_CARRIERS) or carriers.get('status.txt') != row['mark']
                or (row['status'] == 'COMPLETE' and 'result.txt' not in carriers)
                or any(type(mark) is not list or len(mark) != 3
                       or type(mark[0]) is not int or mark[0] != 0
                       or type(mark[1]) is not int or not 0 <= mark[1] <= _SOURCE_BYTES
                       or type(mark[2]) is not str or not re.fullmatch(r'[0-9a-f]{64}', mark[2])
                       for mark in carriers.values())):
            raise ValueError('invalid agy carrier proofs')
    snap = _rows({**raw, 'state': {'running': [], 'last_reading': 0, 'attributed': 0},
                  'launches': [], 'state_mark': _AGY_EMPTY_MARK,
                  'launches_mark': _AGY_EMPTY_MARK}, home, key)
    for row in raw['reports']:
        snap['reports'][row['path']]['carriers'] = row['carriers']
    return snap
'''
chief_ingest = ModuleType("chief_ingest")
exec(compile(CHIEF_INGEST_CODE, "chief_ingest.py", "exec", dont_inherit=True), chief_ingest.__dict__)



def atomic(p, value):
    tmp = p.with_suffix('.tmp')
    with open(tmp, 'w') as f:
        json.dump(value, f, indent=2, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)


def remote(c):
    program = 'import base64\n' + LANE_SOURCE.read_text() + '\nprint(json.dumps(main(json.loads(base64.b64decode(' + repr(base64.b64encode(json.dumps(c).encode()).decode()) + ')))))\n'
    if c.get('op') == 'preflight-baseline':
        # The uploaded lane program has no companion files.
        preamble = ("import sys\nfrom types import ModuleType\n"
                    "helper = ModuleType('brief_preflight')\n"
                    "exec(compile(" + repr(_BRIEF_PREFLIGHT_TEXT)
                    + ", 'brief_preflight.py', 'exec'), helper.__dict__)\n"
                    "sys.modules['brief_preflight'] = helper\n")
        program = preamble + program
    if c.get('op') in {'chief-stream-read', 'chief-stream-ring',
                       'chief-offer-status', 'chief-offer-stage', 'chief-offer-observe'}:
        preamble = ("from types import ModuleType\nchief_ingest = ModuleType('chief_ingest')\n"
                    + "exec(compile(" + repr(CHIEF_INGEST_CODE)
                    + ", 'chief_ingest.py', 'exec'), chief_ingest.__dict__)\n")
        program = preamble + program
        if c.get('bounded') is True and _CHIEF_RPC_DEADLINE.get() is None:
            token = _CHIEF_RPC_DEADLINE.set(time.monotonic() + _CHIEF_PASS_SECONDS)
            try:
                return run_program(program, c.get('machine', 'handheld'), account_dispatch=False)
            finally:
                _CHIEF_RPC_DEADLINE.reset(token)
        return run_program(program, c.get('machine', 'handheld'), account_dispatch=False)
    return run_program(program, c.get('machine', 'handheld'))


class TransportError(RuntimeError):
    """SSH could not establish or retain transport; lane outcome is unknown."""


def breaker_failure(machine):
    state = BREAKER.setdefault(machine, {'failures': 0, 'opened_at': None})
    state['failures'] += 1
    if state['failures'] >= BREAKER_FAILURE_THRESHOLD:
        state['opened_at'] = time.time()


def breaker_success(machine):
    BREAKER[machine] = {'failures': 0, 'opened_at': None}


def work_order_pin(record):
    """Hash registered inputs, accounting only for receipted grade additions.

    A hand edit parks the record. Only Five may re-register or clear its pin.
    Runtime state and evidence are deliberately outside this projection.
    """
    projection = {k: record.get(k) for k in (
        'driver', 'machine', 'sandbox', 'model', 'effort', 'timeout_s',
        'grade_follows', 'seat_pool', 'work_dir')}
    # Absent fields preserve the exact C1 pin of grandfathered records.
    if 'safety_path' in record:
        projection['safety_path'] = record['safety_path']
    if 'grade_folder' in record:
        projection['grade_folder'] = record['grade_folder']
    for key in ('family', 'built_by_five', 'consumer', 'six_plan', 'chief_eligible'):
        if key in record:
            projection[key] = record[key]
    orders = {}
    for stage, w in record['work_orders'].items():
        if stage == 'build' and 'manifest_path' in w:
            orders[stage] = {k: w[k] for k in ('manifest_path', 'manifest_sha256', 'family', 'model', 'work_dir', 'sandbox') if k in w}
            continue
        deps = w['dependencies']
        if stage == 'grade':
            receipt = w.get('bound_dependencies', [])
            count = len(deps) - len(receipt)
            # Compare full pairs with multiplicity: no missing or extra receipt.
            encode = lambda pair: json.dumps(pair, sort_keys=True, separators=(',', ':'))
            if count < 0 or sorted(map(encode, deps[count:])) != sorted(map(encode, receipt)):
                raise ValueError('grade dependency binding receipt mismatch')
            deps = deps[:count]
        order = {k: w[k] for k in ('brief_path', 'brief_sha256', 'result_paths')}
        if 'model' in w:
            order['model'] = w['model']
        if 'sandbox' in w:
            order['sandbox'] = w['sandbox']
        if 'family' in record or record.get('driver', 'conveyor') in ('conveyor', 'external'):
            for key in ('family', 'work_dir', 'effort', 'timeout_s', 'job_root', 'job_started_at'):
                if key in w:
                    order[key] = w[key]
        order['dependency_count'] = len(deps)
        order['dependencies'] = [{k: d[k] for k in ('path', 'sha256')} for d in deps]
        orders[stage] = order
    projection['work_orders'] = orders
    return hashlib.sha256(json.dumps(projection, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def run_program(program, machine='handheld', *, account_dispatch=True):
    key, _, known = ROUTES[machine]
    routes = []
    for route, host in [('lan', LAN_HOSTS[machine]), ('tailscale', TAILSCALE_HOSTS[machine])]:
        # The same host identity is pinned at both addresses; never learn a key.
        pin = host.split('@', 1)[-1] + ' ' + known.split(' ', 1)[1]
        deadline = _CHIEF_RPC_DEADLINE.get() if not account_dispatch else None
        timeout = TRANSPORT_TIMEOUT_SECONDS
        if deadline is not None:
            timeout = min(timeout, deadline - time.monotonic())
            if timeout <= 0:
                break
        try:
            with tempfile.TemporaryDirectory() as td:
                kh = Path(td) / 'known_hosts'
                kh.write_text(pin)
                p = subprocess.run(['ssh', '-i', key, '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8',
                                    '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=3',
                                    '-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile=' + str(kh),
                                    host, 'python3', '-'], input=program, text=True,
                                   capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            routes.append({'route': route, 'host': host, 'outcome': 'timeout'})
            continue
        routes.append({'route': route, 'host': host, 'rc': p.returncode})
        if p.returncode == 255:
            continue
        if p.returncode:
            # The lane answered: do not retry a job or feed the transport breaker.
            raise RuntimeError('SSH probe/launch failed rc=%d via %s: %s' %
                               (p.returncode, route, p.stderr.strip()[-180:]))
        if account_dispatch:
            breaker_success(machine)
        result = json.loads(p.stdout)
        result['transport'] = {'route': route, 'host': host, 'routes': routes}
        return result
    if account_dispatch:
        breaker_failure(machine)
    raise TransportError('SSH probe/launch transport failed on both routes: ' + json.dumps(routes))


def event(p, state, name, **evidence):
    now = time.time()
    events = p.setdefault('events', [])

    def dedupe_key(ev_name, ev_state, ev_evidence):
        if ev_name == 'package-registered':
            return ev_state
        if ev_name == 'launch-intent':
            cfg = ev_evidence.get('configuration', {})
            return (ev_evidence.get('stage'), cfg.get('seat'), cfg.get('attempt_id'))
        if ev_name == 'transport-unknown':
            return ev_evidence.get('reason')

    if name in ('package-registered', 'launch-intent', 'transport-unknown') and events:
        last = events[-1]
        if (last['event'] == name and last['state'] == state
                and dedupe_key(name, state, evidence)
                == dedupe_key(name, last['state'], last.get('evidence', {}))):
            last.update(ts=now, last_repeat_at=now,
                        repeat_count=last.get('repeat_count', 1) + 1)
            p['updated_at'] = now
            # Snapshots are authoritative; the append-only stream omits repeats.
            atomic(ROOT / 'packages' / (p['package_id'] + '.json'), p)
            return
    prev = p.get('state', 'queued')
    p.update(previous_state=prev, state=state, state_changed_at=now, updated_at=now)
    ev = {'ts': now, 'event': name, 'previous_state': prev, 'state': state, 'package_id': p['package_id'], 'evidence': evidence, 'repeat_count': 1}
    ev['event_id'] = p['package_id'] + ':' + str(len(events) + 1)
    p['last_event_id'] = ev['event_id']
    events.append(ev)
    # The package snapshot includes the event, so crash recovery cannot lose a transition.
    atomic(ROOT / 'packages' / (p['package_id'] + '.json'), p)
    with open(ROOT / 'events.jsonl', 'a') as f:
        f.write(json.dumps(ev) + '\n')


def block(p, why, **ev):
    p.update(blocked_reason=why, blocked_owner='five', needs_five=True)
    for w in p.get('work_orders', {}).values():
        observed = w.get('evidence')
        if not observed or observed.get('receipt_state') == 'incomplete':
            continue
        if observed.get('unit_state') not in ('active', 'activating', 'deactivating') and not observed.get('tmux_alive'):
            w['state'] = 'blocked'
    event(p, 'blocked', 'needs-Five', reason=why, **ev)


def validate(p, *, check_grade_folder=True):
    if p.get('driver') == chief_ingest.DRIVER:
        return chief_ingest.validate_record(p)
    if 'consumer' in p or 'six_plan' in p:
        _six_configuration(p)
    if 'safety_path' in p and type(p['safety_path']) is not bool:
        raise ValueError('safety_path must be boolean')
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', p['package_id']):
        raise ValueError('invalid package id')
    if p.get('driver', 'conveyor') not in (*DRIVEN, 'sweep', 'five'):
        raise ValueError('unsupported driver')
    if 'family' in p or p.get('driver', 'conveyor') in ('conveyor', 'external'):
        reject_credential_fields(p)
        check_model(p.get('family', 'codex'), p.get('model'))
    if p.get('driver', 'conveyor') in ('conveyor', 'windmill') and p.get('family', 'codex') != 'codex':
        raise ValueError('non-codex lanes require external driver')
    if 'built_by_five' in p and type(p['built_by_five']) is not bool:
        raise ValueError('built_by_five must be boolean')
    if check_grade_folder:
        validate_grade_folder(p)
    if type(p.get('grade_follows')) is not bool or type(p.get('timeout_s')) is not int or p['timeout_s'] <= 0:
        raise ValueError('grade_follows must be boolean; timeout_s must be a positive integer')
    if not Path(p['work_dir']).is_absolute():
        raise ValueError('work_dir must be absolute')
    if p['effort'] not in ('low', 'medium', 'high', 'xhigh', 'max', 'ultra'):
        raise ValueError('unsupported effort')
    if p['machine'] not in ROUTES:
        raise ValueError('machine must be handheld or pc')
    if 'sandbox' in p and p['sandbox'] not in ('read-only', 'workspace-write', 'danger-full-access'):
        raise ValueError('unsupported sandbox')
    if 'chief_eligible' in p and type(p['chief_eligible']) is not bool:
        raise ValueError('chief_eligible must be boolean')
    if p.get('chief_eligible') is True:
        if p.get('driver', 'conveyor') not in ('windmill', 'conveyor'):
            raise ValueError('chief offers require a conveyor-driven build')
        if p.get('sandbox') not in ('read-only', 'workspace-write', 'danger-full-access'):
            raise ValueError('chief offers require explicit package sandbox')
        for order in p['work_orders'].values():
            if not isinstance(order, dict) or order.get('sandbox') not in (
                    'read-only', 'workspace-write', 'danger-full-access'):
                raise ValueError('chief offers require explicit work-order sandbox')
    seats = p['seat_pool']
    if not seats or any(type(s) is not int or s not in range(1, 6) for s in seats):
        raise ValueError('seat_pool must name seats 1 through 5 for the selected machine')
    if p['grade_follows'] and len(set(seats)) < 2:
        raise ValueError('grade requires a different seat')
    if p.get('requires_owner'):
        raise ValueError('owner gate requires Five')
    for stage in ['build'] + (['grade'] if p['grade_follows'] else []):
        w = p['work_orders'][stage]
        if stage == 'build' and 'manifest_path' in w:
            check_model(w.get('family', p.get('family', 'codex')), w.get('model', p['model']))
            if not p['grade_follows'] or not Path(w['manifest_path']).is_absolute():
                raise ValueError('manifest build requires grade and absolute manifest_path')
            if not re.fullmatch('[a-f0-9]{64}', w.get('manifest_sha256', '')):
                raise ValueError('manifest_sha256 required')
            continue
        family = w.get('family', p.get('family', 'codex'))
        check_model(family, w.get('model', p['model']))
        if p.get('driver', 'conveyor') in ('conveyor', 'windmill') and family != 'codex':
            raise ValueError('non-codex lanes require external driver')
        if p.get('driver') == 'external':
            if not Path(w.get('job_root', '')).is_absolute():
                raise ValueError('external stage requires absolute job_root')
            started = w.get('job_started_at')
            if type(started) not in (int, float) or not 0 < started < float('inf'):
                raise ValueError('external stage requires positive job_started_at')
        for key in ('brief_path', 'brief_sha256', 'dependencies', 'result_paths'):
            if key not in w:
                raise ValueError(stage + ' missing ' + key)
        if not w['result_paths'] or any(Path(n).is_absolute() or '..' in Path(n).parts for n in w['result_paths']):
            raise ValueError('result_paths must be relative to work_dir')
        for d in [{'sha256': w['brief_sha256']}] + w['dependencies']:
            if not re.fullmatch('[a-f0-9]{64}', d['sha256']):
                raise ValueError('expected sha256 required')


def reject_credential_fields(value):
    """C4 records carry configuration references, never credential values."""
    forbidden = {'env', 'environment', 'credentials', 'api_key', 'password',
                 'token', 'access_token', 'refresh_token', 'secret'}
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower() in forbidden:
                raise ValueError('credential and environment fields are forbidden in C4 records')
            reject_credential_fields(child)
    elif isinstance(value, list):
        for child in value:
            reject_credential_fields(child)


def check_model(family, model):
    if family not in FAMILY_MODELS:
        raise ValueError('unsupported family')
    if not isinstance(model, str) or not model.strip():
        raise ValueError('model must be named')
    allowed = FAMILY_MODELS[family]
    if allowed is not None and model not in allowed:
        raise ValueError('unsupported model for family ' + family)


def validate_grade_folder(p):
    if not p.get('grade_follows'):
        return
    build = Path(p['work_orders']['build'].get('work_dir', p['work_dir'])).resolve()
    grade = p['work_orders']['grade']
    # An absent folder in an old snapshot keeps its grandfathered C3 behavior.
    for folder in (p.get('grade_folder'), grade.get('work_dir')):
        if folder is None:
            continue
        path = Path(folder)
        if not path.is_absolute() or path.is_symlink():
            raise ValueError('grade folder must be absolute and non-symlink')
        path = path.resolve()
        if path == build or build in path.parents or path in build.parents:
            raise ValueError('grade folder overlaps build folder')


def store_deliverable_manifest(p, work_dir, manifest):
    p['build_artifact_dir'] = work_dir
    p['deliverable_manifest'] = manifest
    payload = json.dumps(manifest, sort_keys=True, separators=(',', ':'))
    p['deliverable_manifest_sha256'] = hashlib.sha256(payload.encode()).hexdigest()
    p['deliverable_rehash'] = {'outcome': 'pending'}


def rehash_configuration(p, op):
    return {'op': op, 'machine': p['machine'], 'work_dir': p['build_artifact_dir'],
            'manifest': p['deliverable_manifest'],
            'manifest_sha256': p['deliverable_manifest_sha256']}


def rehash_grade(p, cfg):
    if 'grade_context' not in cfg:
        cfg = rehash_configuration(p, 'rehash-grade')
    return remote({**cfg, 'op': 'rehash-grade'})


def recheck_settlement(p):
    """Check the already-recorded output against current bytes, never mint a new baseline."""
    manifest = p.get('deliverable_manifest')
    manifest_sha256 = p.get('deliverable_manifest_sha256')
    work_dir = p.get('build_artifact_dir')
    if not isinstance(manifest, dict) or not manifest or not manifest_sha256 or not work_dir:
        raise ValueError('settlement refused: deliverable manifest or artifact directory missing')
    try:
        if p['state'] == 'grading' and 'grade_folder' in p:
            checked = rehash_grade(p, configuration(p, 'grade', p['seat_pool'][0]))
        else:
            checked = remote(rehash_configuration(p, 'rehash-deliverables'))
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        raise ValueError('settlement refused: artifact verification unavailable') from exc
    if not checked['ok']:
        raise ValueError('settlement refused: ' + checked['reason'])


def verify_manifest(p):
    w = p['work_orders']['build']
    build_dir = w.get('work_dir', p['work_dir'])
    checked = remote({'op': 'verify-manifest', 'machine': p['machine'],
                      'work_dir': build_dir, 'manifest_path': w['manifest_path'],
                      'manifest_sha256': w['manifest_sha256']})
    if not checked['ok']:
        raise ValueError(checked['reason'])
    store_deliverable_manifest(p, build_dir, checked['manifest'])
    p['manifest_verification'] = checked
    grade = p['work_orders']['grade']
    # Idempotent binding: the manifest can be rechecked after a restart.
    if not grade.get('bound_dependencies'):
        for name, sha in checked['manifest'].items():
            dep = {'path': name, 'sha256': sha, 'source_path': str(Path(build_dir) / name)}
            grade['dependencies'].append(dep)
            grade.setdefault('bound_dependencies', []).append(dict(dep))


def safety_grade_allowed(p):
    if not (p.get('safety_path') or p.get('built_by_five')):
        return True
    build, grade = (p['work_orders'][s] for s in ('build', 'grade'))
    if 'family' in p or p.get('driver', 'conveyor') in ('conveyor', 'external') or p.get('built_by_five'):
        return build.get('family', p.get('family', 'codex')) != grade.get('family', p.get('family', 'codex'))
    models = [a.get('model', build.get('model', p['model'])) for a in build.get('attempts', [])]
    models.append(build.get('model', p['model']))
    gm = grade.get('intent', {}).get('model', grade.get('model', p['model']))
    return all(model_family(m) != model_family(gm) for m in models)


def chief_grade_affected(p):
    return 'chief_offer_history' in p or 'chief_assignment' in p


def _chief_grade_scope(path):
    if type(path) is not str:
        raise ValueError('invalid chief grade scope')
    parsed = Path(path)
    if not parsed.is_absolute() or str(parsed) != path or '..' in parsed.parts or parsed == Path('/'):
        raise ValueError('invalid chief grade scope')
    return parsed


def chief_grade_context(p):
    """Read validated launch seats only from prior chiefs on this package's host."""
    history = p.get('chief_offer_history', [])
    if type(history) is not list or len(history) > len(CHIEF_OFFER_ORDER):
        raise ValueError('invalid chief grade history')
    chiefs = list(history)
    if 'chief_assignment' in p:
        chiefs.append(p['chief_assignment']['chief'])
    if not chiefs or any(type(role) is not str or role not in CHIEF_OFFER_ORDER for role in chiefs):
        raise ValueError('invalid chief grade authority')
    machine = p['machine']
    work = _chief_grade_scope(p['work_orders']['build'].get('work_dir', p['work_dir']))
    seats = set()
    for chief in sorted(set(chiefs)):
        home, key = chief_ingest.HOMES[machine, chief]
        stream = Path(home) / ('conveyor-offer-' + p['package_id'])
        answer = remote({'op': 'chief-stream-read', 'machine': machine, 'chief': chief})
        snapshot = answer['snapshot']
        # Use the ingester's source protocol; validate both source watermarks
        # as well as the launch rows. Package work trees need not be located
        # inside a chief home, so use this explicit grade scope rather than
        # the stream-mirroring helper's direct-child requirement.
        for field in ('state_mark', 'launches_mark'):
            mark = snapshot[field]
            if (type(mark) is not list or len(mark) != 3
                    or any(type(value) is not int or value < 0 for value in mark[:2])
                    or type(mark[2]) is not str or not re.fullmatch(r'[0-9a-f]{64}', mark[2])):
                raise ValueError('invalid chief grade source watermark')
        rows = snapshot['launches']
        if type(rows) is not list or len(rows) > 8192:
            raise ValueError('invalid chief grade launch records')
        units = set()
        for row in rows:
            seat, unit = row['seat'], row['unit']
            if (row['chief'] != key or type(seat) is not int or not 1 <= seat <= 16
                    or type(unit) is not str
                    or not re.fullmatch(r'chief-' + re.escape(key) + '-s' + str(seat)
                                        + r'-[0-9]{8}-[0-9]{6}', unit)
                    or type(row['ts']) not in (int, float) or not 0 < row['ts'] < 1e12
                    or unit in units):
                raise ValueError('invalid chief grade launch record')
            units.add(unit)
            directory = _chief_grade_scope(row['dir'])
            if directory in (work, stream) or work in directory.parents or stream in directory.parents:
                seats.add(seat)
    return {'chiefs': tuple(sorted(set(chiefs))), 'seats': frozenset(seats), 'work_dir': str(work)}


def _verified_chief_grade_staffing(p, seat, context):
    """No trusted stable worker/grader identity producer exists in this build.

    The verified ingest above binds machine, chief key, unit and seat;
    neither that source nor caller-supplied grades identify the humans or
    workers across seats. Never infer a positive authorization from them.
    """
    return None


def chief_grade_launch_refusal(p, seat, context):
    """Named guard: only scoped, verified disjoint staffing can pass."""
    if seat in context['seats']:
        return 'chief build launch seat excluded'
    if any(attempt.get('seat') == seat for attempt in p['work_orders']['build'].get('attempts', [])):
        return 'conveyor build attempt seat excluded'
    proof = _verified_chief_grade_staffing(p, seat, context)
    if type(proof) is not dict:
        return 'chief grade staffing provenance unavailable'
    pin = p.get('work_order_pin')
    if (type(pin) is not str or not re.fullmatch(r'[0-9a-f]{64}', pin)
            or proof.get('package_id') != p['package_id'] or proof.get('work_order_pin') != pin
            or proof.get('machine') != p['machine'] or type(proof.get('seat')) is not int
            or proof['seat'] != seat or proof.get('work_dir') != context['work_dir']
            or proof.get('chiefs') != context['chiefs']):
        return 'chief grade staffing provenance does not match this launch'
    grader, workers = proof.get('grader'), proof.get('build_workers')
    if (type(grader) is not str or not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{0,79}', grader)
            or type(workers) is not tuple or len(workers) > 128
            or any(type(worker) is not str or not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{0,79}', worker)
                   for worker in workers)):
        return 'chief grade staffing provenance is invalid'
    if grader in context['chiefs']:
        return 'commanding chief cannot grade its own work'
    if grader in workers:
        return 'chief build worker cannot grade its own work'
    return None


SIX_OVERDUE_S = 3600
SIX_OPEN = ('six-offered', 'six-acked')
REPAIR_CLASSES = frozenset(('brief', 'staging', 'conveyor-design'))


def _six_text(value, limit=512):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError('invalid evidence text')
    return value


def _six_relative(value):
    value = _six_text(value)
    if value.startswith('/') or any(p in ('', '.', '..') for p in value.split('/')):
        raise ValueError('expected relative pinned path')
    return value


def _six_commit(value):
    if not isinstance(value, str) or re.fullmatch(r'[a-f0-9]{40}', value) is None:
        raise ValueError('expected exact commit')
    return value


def _six_time(now):
    if type(now) not in (int, float) or not 0 < now < float('inf'):
        raise ValueError('invalid observation time')
    return now


def _six_configuration(p):
    if (p.get('consumer') != 'six' or p.get('driver') != 'five'
            or not p.get('grade_follows')):
        raise ValueError('expected Five-owned Six external consumer, not a seat record')
    if (p.get('sandbox') not in ('read-only', 'workspace-write', 'danger-full-access')
            or any(w.get('sandbox') not in ('read-only', 'workspace-write', 'danger-full-access')
                   for w in p['work_orders'].values())):
        raise ValueError('Six offer requires every sandbox to be explicit')
    _six_plan(p.get('six_plan'))


def _six_pin(p):
    _six_configuration(p)
    if not p.get('work_order_pin') or p['work_order_pin'] != work_order_pin(p):
        raise ValueError('Six record pin mismatch')


def six_available(p, records):
    """Check under drive.lock before Five materializes any external offer."""
    _six_pin(p)
    return (p.get('state', 'queued') in ('queued', 'briefed') and not p.get('six_offer')
            and not any(r.get('consumer') == 'six' and r.get('state') in SIX_OPEN for r in records))


def _six_plan(offer):
    fields = {'input_commit', 'brief', 'inputs', 'fixtures', 'test_command',
              'acceptance', 'output_branch', 'output_folder'}
    if not isinstance(offer, dict) or set(offer) != fields:
        raise ValueError('incomplete Six offer')
    meta = {
        'input_commit': _six_commit(offer['input_commit']),
        'brief': _six_relative(offer['brief']),
        'output_folder': _six_relative(offer['output_folder']),
    }
    for key in ('inputs', 'fixtures'):
        if not isinstance(offer[key], list) or not offer[key]:
            raise ValueError('expected pinned input and fixture paths')
        meta[key] = [_six_relative(v) for v in offer[key]]
    for key in ('test_command', 'acceptance', 'output_branch'):
        meta[key] = _six_text(offer[key])
    if (not re.fullmatch(r'six/[a-z0-9][a-z0-9._-]{0,100}', meta['output_branch'])
            or not meta['output_folder'].startswith('six-results/')):
        raise ValueError('Six output must use scoped six/ branch and six-results/ folder')
    return meta


def six_materialize(p, offer, *, records, now):
    """Record verified materialization; caller must first hold the slot lock."""
    now = _six_time(now)
    if not six_available(p, records):
        return False
    if not isinstance(offer, dict) or 'materialization_ref' not in offer:
        raise ValueError('materialization receipt required')
    meta = _six_plan({k: v for k, v in offer.items() if k != 'materialization_ref'})
    meta['materialization_ref'] = _six_text(offer['materialization_ref'])
    # Tie the envelope to the immutable registration, not an edit to an
    # already exposed attempt. A different plan needs a new registration.
    if {k: v for k, v in meta.items() if k != 'materialization_ref'} != p.get('six_plan'):
        raise ValueError('offer does not match the pinned Six plan')
    attempt_id = p['package_id'] + '-six-' + p['work_order_pin']
    p['six_offer'] = {**meta, 'attempt_id': attempt_id, 'offered_at': now,
                      'waiting_age_s': 0, 'waiting': 'pending'}
    event(p, 'six-offered', 'six-offer-materialized', attempt_id=attempt_id,
          offered_at=now, input_commit=meta['input_commit'], ref=meta['materialization_ref'])
    return True


def _six_match(p, receipt):
    offer = p.get('six_offer') or {}
    return (receipt.get('package_id') == p['package_id'] and
            bool(offer.get('attempt_id')) and receipt.get('attempt_id') == offer['attempt_id'])


def six_observe(p, *, now, timeout_ref=None):
    """Time thresholds are annotation only; timeout evidence asks Five to check."""
    _six_pin(p)
    now = _six_time(now)
    offer = p.get('six_offer')
    if not offer or p.get('state') not in SIX_OPEN:
        return False
    changed = False
    if p['state'] == 'six-offered' and now >= offer['offered_at']:
        age = int(now - offer['offered_at'])
        state = 'overdue' if age > SIX_OVERDUE_S else 'pending'
        if age != offer['waiting_age_s'] or state != offer['waiting']:
            was = offer['waiting']
            offer.update(waiting_age_s=age, waiting=state)
            event(p, p['state'], 'six-offer-overdue' if state != was else 'six-waiting-age',
                  attempt_id=offer['attempt_id'], waiting_age_s=age, waiting=state)
            changed = True
    if timeout_ref is not None and not offer.get('timeout_check'):
        ref = _six_text(timeout_ref)
        offer['timeout_check'] = dict(at=now, ref=ref, disposition='check-with-six')
        event(p, p['state'], 'six-check-required', attempt_id=offer['attempt_id'],
              timeout_evidence=ref, disposition='check-with-six')
        changed = True
    return changed


def six_ack(p, receipt, *, now):
    _six_pin(p)
    now = _six_time(now)
    if p.get('state') != 'six-offered' or not _six_match(p, receipt):
        return False
    offer = p['six_offer']
    if now < offer['offered_at']:
        raise ValueError('ack predates materialized offer')
    ref = _six_text(receipt.get('ack_ref'))
    offer.update(acked_at=now, offer_to_ack_s=now - offer['offered_at'],
                 waiting_age_s=int(now - offer['offered_at']), waiting='acked')
    event(p, 'six-acked', 'six-offer-acknowledged', attempt_id=offer['attempt_id'],
          acked_at=now, offer_to_ack_s=offer['offer_to_ack_s'], ref=ref)
    return True


def six_result(p, receipt, *, now):
    _six_pin(p)
    now = _six_time(now)
    if p.get('state') != 'six-acked' or not _six_match(p, receipt):
        return False
    offer = p['six_offer']
    if now < offer['acked_at']:
        raise ValueError('result predates ack')
    if (receipt.get('output_branch') != offer['output_branch'] or
            receipt.get('output_folder') != offer['output_folder']):
        raise ValueError('result output target differs from offer')
    result = {'result_commit': _six_commit(receipt.get('result_commit')),
              'test_evidence': _six_text(receipt.get('test_evidence')),
              'result_ref': _six_text(receipt.get('result_ref')),
              'result_at': now, 'ack_to_result_s': now - offer['acked_at'],
              'offer_to_ack_s': offer['offer_to_ack_s']}
    offer.update(result)
    p['awaiting_five'] = True
    event(p, 'built', 'six-result-grade-ready', attempt_id=offer['attempt_id'], **result)
    return True


def repair_route(p, classification, *, seats_available):
    """Return an allowed route from a Five-validated stopped-build receipt.

    No fallback from malformed evidence; this seam is not a report parser.
    Caller authenticates the author, report and current build attempt.
    """
    if (p.get('state') not in ('blocked', 'building', 'repair-needed')
            or type(seats_available) is not bool
            or not isinstance(classification, dict)):
        return None
    if (classification.get('package_id') != p['package_id']
            or classification.get('class') not in REPAIR_CLASSES):
        return None
    proof = classification.get('report_sha256')
    if not isinstance(proof, str) or not re.fullmatch(r'[a-f0-9]{64}', proof):
        return None
    attempts = p.get('repair_attempts', [])
    if not attempts:
        return 'six' if classification['class'] == 'conveyor-design' or not seats_available else 'sol'
    if len(attempts) == 1 and attempts[0]['outcome'] in ('grade-failed', 'blocked'):
        if attempts[0]['report_sha256'] == proof:
            return 'astra'
    return None


def repair_track(p, classification, receipt, *, seats_available):
    """Track an already staged/verified repair child; never stage or launch it."""
    route = repair_route(p, classification, seats_available=seats_available)
    if route is None:
        return False
    if (receipt.get('route') != route or
            receipt.get('parent_package_id') != p['package_id']):
        raise ValueError('repair receipt route or parent mismatch')
    package_id = _six_text(receipt.get('repair_package_id'), 80)
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', package_id) or package_id == p['package_id']:
        raise ValueError('invalid independent repair package')
    history = p.setdefault('repair_attempts', [])
    if any(a['package_id'] == package_id for a in history):
        return False
    manifest = receipt.get('staging_manifest_sha256')
    if not isinstance(manifest, str) or not re.fullmatch(r'[a-f0-9]{64}', manifest):
        raise ValueError('missing verified repair staging manifest')
    ref = _six_text(receipt.get('staging_ref'))
    attempt = {'number': len(history) + 1, 'route': route, 'package_id': package_id,
               'report_sha256': classification['report_sha256'],
               'staging_manifest_sha256': manifest, 'staging_ref': ref,
               'outcome': 'in-flight'}
    history.append(attempt)
    for key in ('blocked_reason', 'blocked_owner', 'needs_five'):
        p.pop(key, None)
    event(p, 'repair-in-flight', 'repair-attempt-staged', **attempt)
    return True


def repair_outcome(p, receipt):
    """Use an authenticated outcome bound to the active repair child."""
    history = p.get('repair_attempts') or []
    if p.get('state') != 'repair-in-flight' or not history:
        return False
    attempt = history[-1]
    if (receipt.get('repair_package_id') != attempt['package_id']
            or receipt.get('parent_package_id') != p['package_id']
            or attempt['outcome'] != 'in-flight'):
        return False
    outcome = receipt.get('outcome')
    if outcome not in ('grade-failed', 'blocked', 'grade-passed'):
        raise ValueError('unknown repair outcome')
    evidence = {'outcome': outcome, 'outcome_ref': _six_text(receipt.get('outcome_ref'))}
    if outcome != 'blocked':
        builder = _six_text(receipt.get('builder_ref'))
        grader = _six_text(receipt.get('grader_ref'))
        if builder == grader or receipt.get('independence_verified') is not True:
            raise ValueError('repair grade lacks independent verifier')
        evidence.update(builder_ref=builder, grader_ref=grader,
                        result_commit=_six_commit(receipt.get('result_commit')))
    attempt.update(evidence)
    if outcome == 'grade-passed':
        state = 'repair-awaiting-audit'
    elif len(history) == 2:
        p.update(blocked_reason='two repair attempts exhausted', blocked_owner='five', needs_five=True)
        state = 'blocked'
    else:
        state = 'repair-needed'
    event(p, state, 'repair-attempt-outcome', **attempt)
    return True


def repair_audit(p, receipt):
    """Record Five's independently verified audit only; no automatic relaunch."""
    if p.get('state') != 'repair-awaiting-audit' or not p.get('repair_attempts'):
        return False
    attempt = p['repair_attempts'][-1]
    if (receipt.get('repair_package_id') != attempt['package_id']
            or receipt.get('parent_package_id') != p['package_id']
            or receipt.get('result_commit') != attempt['result_commit']
            or receipt.get('audit_passed') is not True):
        return False
    ref = _six_text(receipt.get('audit_ref'))
    attempt['audit_ref'] = ref
    event(p, 'repair-audited-awaiting-Five', 'repair-audit-recorded',
          repair_package_id=attempt['package_id'], result_commit=attempt['result_commit'],
          audit_ref=ref)
    return True


def drive_external(p):
    stage = 'grade' if p.get('state') in ('built', 'grading') and p['grade_follows'] else 'build'
    w = p['work_orders'][stage]
    if stage == 'grade':
        if w.get('void_reason'):
            block(p, w['void_reason'])
            return
        if not safety_grade_allowed(p):
            block(p, 'safety_path or built_by_five grade refused: build and grade share a model family')
            return
        if 'grade_folder' in p and not w.get('folder_prepared') and not prepare_grade(p):
            return
    cfg = configuration(p, stage, p['seat_pool'][0])
    ev = remote({**cfg, 'op': 'external-probe', 'job_root': w['job_root'],
                 'job_started_at': w['job_started_at']})
    if not ev['ok']:
        block(p, ev['reason'])
        return
    p.pop('probe_error', None)
    w['evidence'] = ev
    w['last_probe_at'] = time.time()
    carriers = [ev['stage_result'], ev['files']['result.txt'], *ev['deliverables'].values()]
    for carrier in carriers:
        line = carrier.get('first_line') or ''
        if line.strip().startswith('BLOCKED'):
            block(p, line.strip())
            return
    signature = json.dumps({'files': ev['files'], 'deliverables': ev['deliverables']}, sort_keys=True)
    if signature != w.get('external_signature'):
        w['external_signature'] = signature
        w['last_growth_at'] = time.time()
    outcome = observe(w, ev, time.time())
    done = any((x.get('first_line') or '').strip().startswith('DONE') for x in carriers)
    if outcome == 'stale-results':
        block(p, 'stale result evidence: file timestamp missing or before job launch')
        return
    if outcome == 'finished' and done:
        w.update(state='finished-unverified', finished_at=time.time())
        if stage == 'build':
            store_deliverable_manifest(p, cfg['work_dir'],
                                       {n: ev['deliverables'][n]['sha256'] for n in w['result_paths']})
            if p['grade_follows']:
                grade = p['work_orders']['grade']
                for name, sha in p['deliverable_manifest'].items():
                    dep = {'path': name, 'sha256': sha, 'source_path': str(Path(cfg['work_dir']) / name)}
                    grade['dependencies'].append(dep)
                    grade.setdefault('bound_dependencies', []).append(dict(dep))
            else:
                p['awaiting_five'] = True
            event(p, 'built', 'external-build-finished', artifacts=ev['deliverables'])
        else:
            checked = rehash_grade(p, cfg)
            p['deliverable_rehash'] = checked
            if not checked['ok']:
                w.update(state='void', verdict_accepted=False, void_reason='grade void: ' + checked['reason'])
                block(p, w['void_reason'])
                return
            w['verdict_accepted'] = True
            p['awaiting_five'] = True
            event(p, 'grading', 'external-grade-finished-awaiting-Five', artifacts=ev['deliverables'])
    elif time.time() - w['job_started_at'] > cfg['timeout_s'] + DEAD_SECONDS:
        block(p, 'external job root stale: timeout without DONE results')
    else:
        w['state'] = 'running'
        if p.get('state') != ('building' if stage == 'build' else 'grading'):
            event(p, 'building' if stage == 'build' else 'grading', 'external-observing', job_root=w['job_root'])


def configuration(p, stage, seat):
    w = p['work_orders'][stage]
    cfg = {'op': 'launch', 'machine': p['machine'], 'sandbox': w.get('sandbox', p.get('sandbox')), 'seat': seat, 'work_dir': w.get('work_dir', p['work_dir']), 'brief_path': w['brief_path'],
            'brief_sha256': w['brief_sha256'], 'dependencies': w['dependencies'], 'result_paths': w['result_paths'],
            'work_order_id': p['package_id'] + '-' + stage,
            'model': w.get('model', p['model']), 'effort': w.get('effort', p['effort']), 'timeout_s': w.get('timeout_s', p['timeout_s'])}
    if stage == 'grade' and 'grade_folder' in p and 'deliverable_manifest' in p:
        source_work = Path(w.get('work_dir', p['work_dir']))
        deps = []
        for dep in w['dependencies']:
            path = Path(dep['path'])
            if path.is_absolute():
                path = path.relative_to(source_work)
            deps.append({**dep, 'path': str(path),
                         'source_path': dep.get('source_path', str(source_work / path))})
        cfg.update(work_dir=p['grade_folder'], brief_path=str(Path(p['grade_folder']) / '.conveyor-grade-brief.md'),
                   dependencies=deps, grade_context={
                       'manifest': p['deliverable_manifest'],
                       'sha256': p['deliverable_manifest_sha256'],
                       'build_work_dir': p['build_artifact_dir'],
                       'brief_source': str(source_work / w['brief_path'])})
    return cfg


def model_family(model):
    return 'GPT-6.1' if model in ('gpt-6.1-sol', 'gpt-6.1-terra') else model


def prepare_grade(p):
    grade = p['work_orders']['grade']
    try:
        cfg = configuration(p, 'grade', p['seat_pool'][0])
    except ValueError as exc:
        block(p, 'grade folder preparation failed: ' + str(exc))
        return False
    prepared = remote({**cfg, 'op': 'prepare-grade'})
    if not prepared['ok']:
        block(p, 'grade folder preparation failed: ' + prepared['reason'])
        return False
    grade['folder_prepared'] = True
    event(p, p['state'], 'grade-folder-prepared', folder=p['grade_folder'],
          manifest_sha256=p['deliverable_manifest_sha256'])
    return True


def observe(w, ev, now):
    if ev.get('receipt_state') == 'incomplete':
        return 'unknown'
    # Suspicion belongs to one job, including across durable restarts.
    job_key = json.dumps(w.get('job'), sort_keys=True)
    if w.get('suspect_job') != job_key:
        for key in ('suspect_since', 'suspect_outcome', 'suspect_job', 'suspect_progress'):
            w.pop(key, None)
    # Hash/size change, not transcript mtime: the driver rewrites static pane captures every two seconds.
    signature = json.dumps({'transcript': ev['files']['transcript.txt'].get('sha256'), 'rollout': ev['rollout']}, sort_keys=True)
    if signature != w.get('activity_signature'):
        w['activity_signature'] = signature
        w['last_growth_at'] = now
    quiet = now - w.get('last_growth_at', now)
    result = ev['files']['result.txt']['exists'] or ev['stage_result']['exists'] or any(v['exists'] for v in ev['deliverables'].values())
    w['ever_result_seen'] = bool(result or w.get('ever_result_seen'))
    result = w['ever_result_seen']
    artifacts = [ev['deliverables'].get(name, {}) for name in w['result_paths']]
    markers = [m for m in (ev['files']['result.txt'], ev['stage_result']) if m['exists']]
    all_results = all(v.get('exists') and v['size'] > 0 for v in artifacts)
    live = ev['unit_state'] in ('active', 'activating', 'deactivating') or ev['tmux_alive']
    if markers and all_results and not live and quiet >= 45:
        launched_at = (w.get('job') or {}).get('launched_at', w.get('job_started_at'))

        def fresh(file):
            stamp = file.get('mtime')
            return (type(stamp) in (int, float) and math.isfinite(stamp)
                    and type(launched_at) in (int, float) and math.isfinite(launched_at)
                    and stamp >= launched_at)

        return 'finished' if all(map(fresh, markers + artifacts)) else 'stale-results'
    if not ev['files']['status.txt']['exists'] and not result and quiet >= DEAD_SECONDS:
        return 'ambiguous' if live else 'dead'
    if ev['files']['status.txt']['exists'] and not live and quiet >= 45:
        return 'failed'
    return 'running'


def acquire_preflight_brief(p, w):
    """Return exact lane brief bytes, or None for a reported lane file miss."""
    reply = remote({'op': 'preflight-brief', 'machine': p['machine'],
                    'work_dir': p['work_dir'], 'brief_path': w['brief_path']})
    if not isinstance(reply, dict):
        raise ValueError('invalid lane brief response')
    fields = reply.keys() - {'transport'}  # run_program attaches route evidence.
    if (fields == {'ok', 'reason'} and reply['ok'] is False
            and reply['reason'] == 'lane brief missing or unreadable'):
        return None
    if (fields != {'ok', 'brief_b64'} or reply['ok'] is not True
            or not isinstance(reply['brief_b64'], str)):
        raise ValueError('invalid lane brief response')
    encoded = reply['brief_b64']
    raw = base64.b64decode(encoded, validate=True)
    if base64.b64encode(raw).decode('ascii') != encoded:
        raise ValueError('invalid lane brief encoding')
    return raw


def acquire_preflight_baseline(cfg, dependencies):
    """Return validated lane observations, or an unavailable cause."""
    try:
        reply = remote(cfg)
    except Exception as exc:
        return None, 'runner transport or crash: ' + type(exc).__name__
    if isinstance(reply, dict):
        if reply.get('ok') is False and reply.get('outcome') == 'unavailable':
            cause = reply.get('cause')
            if isinstance(cause, str) and cause:
                return None, cause
        if (reply.get('ok') is True and isinstance(reply.get('tree_sha256'), str)
                and re.fullmatch('[0-9a-f]{64}', reply['tree_sha256'])
                and isinstance(reply.get('screen_hits'), list)
                and all(isinstance(hit, dict) for hit in reply['screen_hits'])):
            if reply.get('dependency_sha256') != [dep['sha256'] for dep in dependencies]:
                return None, 'lane dependency observations do not match registered pins'
            return reply, None
    return None, 'invalid lane baseline response'


def chief_pre_drive(p, *, mode, admission, transport, emit, park, now,
                    allowed_homes=None, diagnostics=None):
    """Run under drive.lock. Return True when direct drive must not run."""
    if mode not in ('disabled', 'shadow', 'enabled'):
        mode = 'disabled'
    shadow = mode == 'shadow'
    # Offer policy is narrower than the read-only observation roster. Keep the
    # intersection even if somebody widens the ordering constant by mistake.
    offer_homes = {home for home in chief_ingest.HOMES if home[1] in ('seven', 'eight')}
    if allowed_homes is not None:
        if (type(allowed_homes) not in (tuple, list, set, frozenset)
                or any(type(home) is not tuple or len(home) != 2
                       or any(type(v) is not str for v in home)
                       or home not in chief_ingest.HOMES for home in allowed_homes)):
            offer_homes = set()
        else:
            offer_homes.intersection_update(allowed_homes)

    def preview(decision, **evidence):
        if diagnostics is not None:
            diagnostics.append(dict(package_id=p['package_id'], machine=p.get('machine'),
                                    decision=decision, **evidence))
        return False

    assignment = p.get('chief_assignment')
    state = p.get('state', 'queued')
    if shadow and assignment:
        return preview('existing-assignment')  # no staging, observation, reclaim or park
    if state in TERMINAL or p.get('awaiting_five') or p.get('driver', 'conveyor') not in ('windmill', 'conveyor'):
        return bool(assignment)
    if mode == 'disabled' and not assignment:
        return False
    ordered = tuple(chief for chief in CHIEF_OFFER_ORDER if (p.get('machine'), chief) in offer_homes)
    if not assignment and not ordered:
        return preview('no-approved-home') if shadow else False
    if assignment and mode == 'enabled' and (p.get('machine'), assignment['chief']) not in offer_homes:
        return True  # preserve ownership; do not observe or stage outside rollout scope
    if not assignment and state != 'queued':
        return False
    if not assignment and 'chief_eligible' not in p:
        return False  # frozen legacy records retain the original direct path
    if shadow and (type(p.get('work_orders')) is not dict
                   or type(p['work_orders'].get('build')) is not dict):
        return preview('invalid-configuration')
    build = p['work_orders']['build']
    if not assignment and (build.get('job') or build.get('intent') or build.get('attempts') or 'manifest_path' in build):
        return False

    def write(new_state, name, **evidence):
        emit(p, new_state, name, **evidence)

    def fall_back(reason, unreadable=()):
        if shadow:
            return preview(reason, unreadable=list(unreadable))
        if not p.get('chief_fallback'):
            p['chief_fallback'] = reason
            write(state, 'chief-direct-fallback', reason=reason, unreadable=list(unreadable))
        return False

    if not assignment and p.get('chief_fallback'):
        return False
    if p.get('chief_eligible') is False and not assignment:
        return fall_back('single-small-package')
    try:
        validate(p, check_grade_folder=False)
        if p.get('chief_eligible') is not True or work_order_pin(p) != p.get('work_order_pin'):
            raise ValueError('chief path requires matching work order pin')
    except (ValueError, KeyError, TypeError):
        if shadow:
            return preview('invalid-configuration')
        park(p, 'chief path refused: invalid configuration or work order pin')
        return True

    def rpc(op, chief, **fields):
        return transport({'op': op, 'machine': p['machine'], 'chief': chief,
                          'package_id': p['package_id'], 'work_dir': build.get('work_dir', p['work_dir']),
                          **fields})

    def stage_offer(chief):
        # The same narrow admission gate is re-run before staging, but a hold
        # cannot create an offer or a direct launch.
        reason, evidence = admission('build')
        if reason:
            build['waiting_reason'] = reason
            write(state, 'admission-held', stage='build', chief=chief, admission=evidence)
            return True
        build.pop('waiting_reason', None)
        current = p.get('chief_assignment')
        if current is None:
            current = dict(chief=chief, pre_offer_state=state, offered_at=now,
                           last_activity_at=now, materialized=False)
            p['chief_assignment'] = current
            if p.get('chief_offer_history'):
                p['chief_reoffer_count'] = 1
            write('chief-offered', 'chief-offer-intent', chief=chief, admission=evidence)
        staged = rpc('chief-offer-stage', chief, brief_path=build['brief_path'],
                     brief_sha256=build['brief_sha256'], work_order_pin=p['work_order_pin'],
                     sandbox=p['sandbox'], pool=evidence.get('used_percent'), orders={name: {'sandbox': w['sandbox']}
                     for name, w in p['work_orders'].items()},
                     result_paths=build['result_paths'], dependencies=[
                         {'path': dep['path'], 'sha256': dep['sha256']} for dep in build['dependencies']])
        if not isinstance(staged, dict) or staged.get('ok') is not True:
            park(p, 'chief offer staging unavailable or inconsistent', chief=chief)
            return True
        current['materialized'] = True
        write('chief-offered', 'package-offered', chief=chief, admission=evidence)
        return True

    if assignment:
        chief = assignment['chief']
        if not assignment['materialized']:
            return True if mode == 'disabled' else stage_offer(chief)
        observed = rpc('chief-offer-observe', chief, offered_at=assignment['offered_at'])
        if not isinstance(observed, dict) or observed.get('ok') is not True:
            park(p, 'chief assignment observation unavailable', chief=chief)
            return True
        status = observed.get('status')
        if status in ('COMPLETE', 'PARTIAL'):
            # The charter supplies status, not a verified artifact manifest or
            # cross-seat worker identities. Do not mint either from a report.
            park(p, 'chief completion requires Five: deliverables and independence not verified',
                 chief=chief, report=observed.get('report'), chief_status=status)
            return True
        activity = observed.get('activity')
        if (type(activity) is not str or not re.fullmatch(r'[a-f0-9]{64}', activity)
                or observed.get('liveness') not in ('none', 'live', 'unknown')):
            park(p, 'chief activity evidence invalid', chief=chief)
            return True
        liveness = observed['liveness']
        if status == 'BLOCKED' and liveness != 'none':
            park(p, 'chief reported block; live or unverified worker prevents reassignment',
                 chief=chief, report=observed.get('report'))
            return True
        if liveness == 'unknown':
            park(p, 'chief job attribution unavailable; reclaim not proven safe', chief=chief)
            return True
        first = 'activity' not in assignment
        updated = first or assignment.get('activity') != activity or liveness == 'live'
        if updated:
            assignment.update(activity=activity, last_activity_at=now)
        if (observed.get('accepted') is True and state != 'chief-held'
                and status != 'BLOCKED'):
            state = 'chief-held'
            write(state, 'chief-offer-accepted', chief=chief)
        elif updated and status != 'BLOCKED':
            write(state, 'chief-activity-observed', chief=chief)
        stalled = (status != 'BLOCKED' and not updated and liveness == 'none'
                   and now - assignment['last_activity_at'] >= CHIEF_STALL_TIMEOUT_S)
        if status != 'BLOCKED' and not stalled:
            return True
        state = assignment['pre_offer_state']
        p.pop('chief_assignment')
        used = p.setdefault('chief_offer_history', [])
        used.append(chief)
        write(state, 'chief-blocked-returned' if status == 'BLOCKED' else 'chief-stall-reclaimed',
              chief=chief, report=observed.get('report'), offered_at=assignment['offered_at'],
              last_activity_at=assignment['last_activity_at'], timeout_s=CHIEF_STALL_TIMEOUT_S)
        if len(used) >= 2 or mode == 'disabled':
            return fall_back('re-offers-exhausted')

    unreadable = []
    offered_chief = None
    used = p.get('chief_offer_history', [])
    for chief in ordered:
        if chief in used:
            continue
        try:
            room = rpc('chief-offer-status', chief)
        except (OSError, ValueError, RuntimeError):
            unreadable.append(chief)
            continue
        if not isinstance(room, dict) or room.get('ok') is not True or type(room.get('loaded')) is not bool:
            unreadable.append(chief)
            continue
        if not room['loaded']:
            offered_chief = chief
            break
    if offered_chief is None:
        return fall_back('all-chiefs-loaded' if not used else 'replacement-chief-loaded', unreadable)
    if shadow:
        return preview('would-offer', chief=offered_chief, unreadable=unreadable)
    if unreadable:
        write(state, 'chief-capacity-unavailable', chiefs=unreadable)
    if mode != 'enabled':
        return False
    return stage_offer(offered_chief)


def drive(p, reserved):
    if ('consumer' in p or p.get('state', '').startswith('repair-')
            or p.get('chief_assignment') or p.get('driver') == chief_ingest.DRIVER):
        return
    if not ROUTE_ENABLED.get(p.get('machine'), True):
        return
    if p.get('state') in ('accepted', 'rejected', 'cancelled'):
        return
    if p.get('driver', 'conveyor') not in DRIVEN or p.get('state') == 'blocked' or p.get('awaiting_five'):
        return
    if 'work_order_pin' in p:
        try:
            matches = work_order_pin(p) == p['work_order_pin']
        except (ValueError, KeyError, TypeError):
            matches = False
        if not matches:
            block(p, 'work_order_pin mismatch: record no longer matches the work order registered under its pin')
            return
    try:
        # Registration owns folder refusal. Stored snapshots retain C3 drive
        # semantics; the pin check above still rejects altered pinned inputs.
        validate(p, check_grade_folder=False)
    except (ValueError, KeyError, TypeError) as e:
        block(p, str(e))
        return
    if 'manifest_path' in p['work_orders']['build'] and p.get('state', 'queued') == 'queued':
        try:
            verify_manifest(p)
        except ValueError as exc:
            block(p, str(exc))
            return
        event(p, 'built', 'manifest-build-verified')
    if p.get('driver') == 'external':
        drive_external(p)
        return
    if p.get('state', 'queued') == 'queued':
        event(p, 'queued', 'package-registered')
    stage = 'grade' if p.get('state') in ('built', 'grading') and p['grade_follows'] else 'build'
    w = p['work_orders'][stage]
    if stage == 'grade' and w.get('void_reason'):
        block(p, w['void_reason'])
        return
    if stage == 'build' and p.get('driver', 'conveyor') in ('windmill', 'conveyor') and not w.get('job') and not w.get('intent'):
        if not w.get('preflight_complete') or w.get('preflight', {}).get('outcome') == 'pass':
            w.pop('preflight_complete', None)
            try:
                brief_bytes = acquire_preflight_brief(p, w)
            except Exception as exc:
                w['preflight'] = {'outcome': 'unavailable', 'cause': 'runner transport or crash: ' + type(exc).__name__}
                block(p, 'preflight-unavailable: ' + w['preflight']['cause'], preflight=w['preflight'])
                return
            if brief_bytes is None:
                w['preflight'] = {'outcome': 'unavailable', 'cause': 'lane brief missing or unreadable'}
                block(p, 'preflight-unavailable: ' + w['preflight']['cause'], preflight=w['preflight'])
                return
            else:
              try:
                actual_brief_sha = hashlib.sha256(brief_bytes).hexdigest()
                if w.get('brief_sha256') and actual_brief_sha != w['brief_sha256']:
                    evidence = {'expected': w['brief_sha256'], 'actual': actual_brief_sha}
                    w['preflight'] = {'outcome': 'brief-defective', 'claims_hash': actual_brief_sha, 'mismatches': [evidence]}
                    block(p, 'brief-defective: brief.sha256 expected=' + w['brief_sha256'] + ' actual=' + actual_brief_sha, preflight=evidence)
                    return
                claims = brief_preflight.parse_claims(brief_bytes.decode())
                if claims is None:
                    w['preflight'] = {'outcome': 'not-verified', 'limit': 'brief has no baseline claims'}
                    w['preflight_complete'] = True
                else:
                    cwd = Path(claims['suite']['cwd'])
                    work = Path(w.get('work_dir', p['work_dir']))
                    if cwd.is_absolute() or '..' in cwd.parts:
                        raise brief_preflight.ClaimsError('baseline-claims-malformed', 'suite.cwd must be relative')
                    dependencies = [{k: d[k] for k in ('path', 'sha256')} for d in w.get('dependencies', [])]
                    baseline, cause = acquire_preflight_baseline({
                        'op': 'preflight-baseline', 'machine': p['machine'], 'work_dir': str(work),
                        'cwd': claims['suite']['cwd'], 'dependencies': dependencies,
                        'screen_claims': {k: claims[k] for k in ('frozen_tests', 'behavior_changes')},
                    }, dependencies)
                    if baseline is None:
                        w['preflight'] = {'outcome': 'unavailable', 'cause': cause}
                        block(p, 'preflight-unavailable: ' + cause, preflight=w['preflight'])
                        return
                    tree_sha = baseline['tree_sha256']
                    screen = baseline['screen_hits']
                    cache_key = hashlib.sha256(json.dumps({'baseline_version': 1, 'brief': actual_brief_sha,
                        'machine': p['machine'], 'work_dir': str(work), 'dependencies': dependencies,
                        'tree': tree_sha, 'screen_hits': screen, 'sandbox': w.get('sandbox', p.get('sandbox')),
                        'runner_version': 2}, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                    cached = w.get('preflight_cache')
                    if (cached and cached.get('cache_key') == cache_key and cached.get('outcome') == 'pass'
                            and cached['evidence'].get('tree_sha256') == tree_sha
                            and cached['evidence'].get('screen_hits') == screen):
                        w['preflight'] = cached['evidence']
                        w['preflight_complete'] = True
                    else:
                        cfg = {'op': 'preflight-suite', 'machine': p['machine'], 'work_dir': str(work),
                               'sandbox': w.get('sandbox', p.get('sandbox')),
                               'cwd': claims['suite']['cwd'], 'command': claims['suite']['command'],
                               'timeout_s': w.get('timeout_s', p['timeout_s']), 'gates': claims['gates']}
                        try:
                            actual = remote(cfg)
                        except Exception as exc:
                            w['preflight'] = {'outcome': 'unavailable', 'cause': 'runner transport or crash: ' + type(exc).__name__}
                            block(p, 'preflight-unavailable: ' + w['preflight']['cause'], preflight=w['preflight'])
                            return
                        if not actual.get('ok'):
                            if actual.get('outcome') == 'unverifiable':
                                mismatch = [{'path': 'suite.command', 'expected': 'python3 -m unittest discover -s tests', 'actual': 'unallowlisted command'}]
                            else:
                                w['preflight'] = {'outcome': 'unavailable', 'cause': actual.get('cause', 'preflight runner failed')}
                                block(p, 'preflight-unavailable: ' + w['preflight']['cause'], preflight=w['preflight'])
                                return
                        else:
                            mismatch = brief_preflight.compare_suite(claims['suite'], actual)
                            if len(actual.get('gates', [])) != len(claims['gates']):
                                mismatch.append({'path': 'gates', 'expected': len(claims['gates']), 'actual': len(actual.get('gates', []))})
                            for gate, result in zip(claims['gates'], actual.get('gates', [])):
                                if isinstance(result.get('actual'), dict) and 'unverifiable' in result['actual']:
                                    mismatch.append({'path': 'gates.' + str(gate.get('name')), 'expected': gate.get('expected'), 'actual': result['actual']})
                                elif brief_preflight.canonical(result.get('actual')) != brief_preflight.canonical(gate.get('expected')):
                                    mismatch.append({'path': 'gates.' + str(gate.get('name')), 'expected': gate.get('expected'), 'actual': result.get('actual')})
                            mismatch.extend({'path': 'frozen_tests', 'expected': 'no declared conflict', 'actual': hit} for hit in screen)
                            before = actual.get('tree_sha256_before')
                            after = actual.get('tree_sha256_after')
                            if before != tree_sha or after != tree_sha:
                                cause = ('staged tree changed during scratch run' if before != after
                                         else 'staged tree changed between baseline observation and scratch run')
                                w['preflight'] = {'outcome': 'unavailable', 'cause': cause}
                                block(p, 'preflight-unavailable: ' + cause, preflight=w['preflight'])
                                return
                        evidence = {'claims_sha256': actual_brief_sha,
                                    'sandbox': cfg['sandbox'], 'runner_version': 2,
                                    'input_sha256': actual.get('input_sha256', {}),
                                    'suite': {k: actual.get(k) for k in ('tests_run','passed','failed','errors','skipped','failures')} if actual.get('ok') else None,
                                    'gates': actual.get('gates', []) if actual.get('ok') else [],
                                    'screen_hits': screen, 'tree_sha256': actual.get('tree_sha256_before')}
                        if mismatch:
                            mismatch = mismatch[:12]
                            first = mismatch[0]
                            evidence['mismatches'] = mismatch
                            w['preflight'] = {'outcome': 'brief-defective', **evidence}
                            block(p, 'brief-defective: ' + str(first['path']) + ' expected=' + json.dumps(first.get('expected'), sort_keys=True) + ' actual=' + json.dumps(first.get('actual'), sort_keys=True), preflight=evidence)
                            return
                        w['preflight'] = {'outcome': 'pass', **evidence}
                        w['preflight_cache'] = {'cache_key': cache_key, 'outcome': 'pass', 'evidence': w['preflight']}
                        w['preflight_complete'] = True
              except brief_preflight.ClaimsError as exc:
                w['preflight'] = {'outcome': 'brief-defective', 'category': exc.category, 'detail': str(exc)}
                block(p, 'brief-defective: claims expected=parseable canonical block actual=' + exc.category + ': ' + str(exc), preflight=w['preflight'])
                return
              except (OSError, KeyError, TypeError, ValueError, RuntimeError) as exc:
                w['preflight'] = {'outcome': 'unavailable', 'cause': 'scratch setup: ' + type(exc).__name__}
                block(p, 'preflight-unavailable: ' + w['preflight']['cause'], preflight=w['preflight'])
                return
    w.setdefault('work_order_id', p['package_id'] + '-' + stage)
    p['current_work_order_id'] = w['work_order_id']
    job = w.get('job')
    if job:
        cfg = configuration(p, stage, job['seat'])
        ev = remote({**cfg, 'op': 'probe', 'job': job})
        p.pop('probe_error', None)
        w['evidence'] = ev
        if ev.get('receipt_state') == 'incomplete':
            w['waiting_reason'] = 'launch receipt incomplete: ' + ev['receipt_reason']
            w['last_probe_at'] = time.time()
            return
        w.pop('waiting_reason', None)
        if ev.get('job'):
            job = ev['job']
            w.update(job=job, job_id=job['job_id'])
            for index, attempt in enumerate(w.get('attempts', [])):
                if attempt.get('attempt_id') == job.get('attempt_id'):
                    w['attempts'][index] = job
        outcome = observe(w, ev, time.time())
        now = time.time()
        w['last_probe_at'] = now
        if outcome == 'stale-results':
            block(p, 'stale result evidence: file timestamp missing or before job launch')
            return
        live = ev['unit_state'] in ('active', 'activating', 'deactivating') or ev['tmux_alive']
        # Results forbid a retry, even if they later disappear. Once that job
        # has ended, the timeout bounds how long incomplete results can wait.
        # Leave no-result launches on the original dead/suspect clocks.
        reconciled = (outcome != 'finished' and w.get('ever_result_seen', False)
                      and not live and now - w['last_growth_at'] >= 45
                      and now - job['launched_at'] > cfg['timeout_s'])
        if reconciled:
            outcome = 'finished'
        if outcome == 'finished':
            for key in ('suspect_since', 'suspect_outcome', 'suspect_job', 'suspect_progress'):
                w.pop(key, None)
            w['finished_at'] = time.time()
            w['state'] = 'finished-unverified'
            if stage == 'build' or reconciled:
                carriers = [ev['stage_result'], ev['files']['result.txt']]
                carriers += [ev['deliverables'].get(n, {}) for n in w['result_paths']]
                for carrier in carriers:
                    line = carrier.get('first_line')
                    if line is not None and line.strip().startswith('BLOCKED'):
                        block(p, line.strip())
                        return
            if stage == 'build':
                store_deliverable_manifest(p, cfg['work_dir'],
                                           {n: ev['deliverables'][n].get('sha256', '') for n in w['result_paths']})
                # Bind grade dependencies to the collected build hashes before launching it.
                if p['grade_follows']:
                    grade = p['work_orders']['grade']
                    # An absent hash stays invalid; existing grade checks
                    # must refuse missing inputs rather than skip them.
                    for n in w['result_paths']:
                        meta = ev['deliverables'][n]
                        dep = {'path': n, 'sha256': meta.get('sha256', '')}
                        if 'grade_folder' in p or grade.get('work_dir', p['work_dir']) != cfg['work_dir']:
                            dep['source_path'] = os.path.join(cfg['work_dir'], n)
                        grade['dependencies'].append(dep)
                        grade.setdefault('bound_dependencies', []).append(dict(dep))
                else:
                    p['awaiting_five'] = True
                event(p, 'built', 'build-finished', job_id=job['job_id'], artifacts=ev['deliverables'])
                if p['grade_follows'] and 'grade_folder' in p:
                    prepare_grade(p)
            else:
                if 'deliverable_manifest' in p:
                    checked = rehash_grade(p, cfg)
                    p['deliverable_rehash'] = checked
                    if not checked['ok']:
                        w['state'] = 'void'
                        w['verdict_accepted'] = False
                        w['void_reason'] = 'grade void: ' + checked['reason']
                        p.pop('awaiting_five', None)
                        block(p, 'grade void: ' + checked['reason'], rehash=checked)
                        return
                    w['verdict_accepted'] = True
                p['awaiting_five'] = True
                event(p, 'grading', 'grade-finished-awaiting-Five', job_id=job['job_id'], artifacts=ev['deliverables'])
            return
        # Keep result-file activity separate from the existing dead-launch clock.
        # Include mtime here: a rewritten deliverable is progress even at the same hash.
        progress = {'activity': w.get('activity_signature'),
                    'deliverables': ev['deliverables'], 'stage_result': ev['stage_result'],
                    'result': ev['files']['result.txt']}
        progress = json.dumps(progress, sort_keys=True)
        live = ev['unit_state'] in ('active', 'activating', 'deactivating') or ev['tmux_alive']
        results_present = (ev['files']['result.txt']['exists'] or ev['stage_result']['exists']
                           or any(v['exists'] for v in ev['deliverables'].values()))
        if 'suspect_since' in w:
            if live or progress != w['suspect_progress']:
                for key in ('suspect_since', 'suspect_outcome', 'suspect_job', 'suspect_progress'):
                    w.pop(key, None)
            elif time.time() - w['suspect_since'] >= SUSPECT_WINDOW_SECONDS and not results_present:
                reason = 'terminal failure or ambiguous live launch; no automatic work retry'
                if time.time() - job['launched_at'] > cfg['timeout_s'] + DEAD_SECONDS:
                    reason = 'timeout with unresolved evidence; never duplicate a job with results'
                block(p, reason, probe=ev)
                return
            else:
                # A disappearing status file must not turn suspicion into a dead retry.
                outcome = 'running'
        elif outcome in ('failed', 'ambiguous'):
            w.update(suspect_since=time.time(), suspect_outcome=outcome,
                     suspect_job=json.dumps(job, sort_keys=True), suspect_progress=progress)
        if outcome == 'dead':
            for key in ('suspect_since', 'suspect_outcome', 'suspect_job', 'suspect_progress'):
                w.pop(key, None)
            w.setdefault('dead_attempts', []).append(job)
            event(p, p['state'], 'dead-launch-detected', job_id=job['job_id'], probe=ev,
                  last_growth_at=w['last_growth_at'], quiet_seconds=time.time()-w['last_growth_at'])
            if len(w['attempts']) >= 2:
                block(p, 'second dead launch', attempts=w['attempts'], probe=ev)
            else:
                w['job'] = None
                w.pop('state', None)
                w.pop('activity_signature', None)
                w.pop('last_growth_at', None)
                event(p, p['state'], 'retry-pending-on-another-seat', excluded_seat=job['seat'])
        elif (not w.get('ever_result_seen')
              and time.time() - job['launched_at'] > cfg['timeout_s'] + DEAD_SECONDS):
            block(p, 'timeout with unresolved evidence; never duplicate a job with results', probe=ev)
        return
    chief_grade = None
    if stage == 'grade':
        build = p['work_orders']['build']
        if not safety_grade_allowed(p):
            block(p, 'safety_path or built_by_five grade refused: build and grade share a model family')
            return
        if chief_grade_affected(p):
            try:
                chief_grade = chief_grade_context(p)
            except (OSError, RuntimeError, KeyError, TypeError, ValueError, AttributeError):
                block(p, 'chief grade independence refused: launch provenance unavailable')
                return
        if (chief_grade is None and 'grade_folder' in p and 'deliverable_manifest' in p
                and not w.get('folder_prepared')):
            if not prepare_grade(p):
                return
    # Reserve unresolved launch intents too: a lost SSH reply can hide a live job.
    # An intent may always reconcile itself, even when the cap has since fallen.
    if not w.get('intent') and sum(m == p['machine'] for m, _ in reserved) >= MACHINE_CONCURRENCY_CAP[p['machine']]:
        w['waiting_reason'] = 'machine concurrency cap'
        return
    excluded = {a['seat'] for a in w.get('attempts', [])}
    if stage == 'grade':
        # Exclude every builder attempt, including one that died.
        excluded.update(a['seat'] for a in p['work_orders']['build'].get('attempts', []))
        if chief_grade is not None:
            excluded.update(chief_grade['seats'])
    candidates = [s for s in p['seat_pool'] if s not in excluded and (p['machine'], s) not in reserved]
    if w.get('intent'):
        candidates = [w['intent']['seat']]
    if not candidates:
        if chief_grade is not None and set(p['seat_pool']) <= excluded:
            block(p, 'chief grade independence refused: all grade seats excluded')
            return
        w['waiting_reason'] = 'no free different seat'
        return
    if w.get('intent'):
        candidates = [w['intent']['seat']]
    w.pop('waiting_reason', None)
    chief_grade_denials = []
    for seat in candidates:
        if chief_grade is not None:
            reason = chief_grade_launch_refusal(p, seat, chief_grade)
            if reason:
                chief_grade_denials.append(reason)
                if w.get('intent'):
                    # The saved launch call may create a job if the marker
                    # is absent. Never replay a disallowed grade intent.
                    break
                continue
            if 'grade_folder' in p and 'deliverable_manifest' in p and not w.get('folder_prepared'):
                if not prepare_grade(p):
                    return
        cfg = configuration(p, stage, seat)
        cfg['prior_jobs'] = w.get('attempts', [])
        cfg['attempt_id'] = '%s-%s-%d' % (p['package_id'], stage, len(w.get('attempts', [])) + 1)
        cfg = w.get('intent', cfg)
        hold, admission = admission_decision(stage)
        if hold:
            w['waiting_reason'] = hold
            event(p, p['state'], 'admission-held', stage=stage, reason=hold, admission=admission)
            return _ADMISSION_HELD
        w['intent'] = cfg
        event(p, p['state'], 'launch-intent', stage=stage, configuration=cfg, admission=admission)
        rec = remote(cfg)
        p.pop('probe_error', None)
        if rec.get('receipt_state') == 'incomplete':
            w['waiting_reason'] = 'launch receipt incomplete: ' + rec['receipt_reason']
            w['evidence'] = rec
            reserved.add((p['machine'], seat))
            return
        w.pop('intent', None)
        if not rec['ok']:
            if rec['error_class'] == 'busy':
                continue
            block(p, rec['reason'], stage=stage, preflight=rec)
            return
        w.setdefault('attempts', []).append(rec)
        w.update(job=rec, lane_key=rec['lane_key'], job_id=rec['job_id'], state='running', last_growth_at=time.time())
        reserved.add((p['machine'], rec['seat']))
        if stage == 'build' and p['state'] == 'queued':
            event(p, 'briefed', 'dependencies-verified', checks=rec['checks'])
        p[stage + 'er_lane_key' if stage == 'build' else 'grader_lane_key'] = rec['lane_key']
        event(p, 'building' if stage == 'build' else 'grading', stage + '-launched', launch=rec, driver='windmill', admission=admission)
        return
    if chief_grade_denials:
        block(p, 'chief grade independence refused: ' + chief_grade_denials[0])


class PackageRecordError(ValueError):
    """Fixed diagnostic for a record that cannot participate in this cycle."""


def package_cycle_data(path, p):
    """Check the state the cycle consumes outside drive's own validation."""
    if (not isinstance(p, dict) or
            not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', path.stem) or
            p.get('package_id') != path.stem):
        raise PackageRecordError('invalid package object or filename/id mismatch')
    machine = p.get('machine')
    if ((machine is not None and not isinstance(machine, str)) or
            any(key in p and not isinstance(p[key], str) for key in ('state', 'driver', 'family')) or
            not isinstance(p.get('work_orders', {}), dict)):
        raise PackageRecordError('invalid package state fields')

    events = p.get('events', [])
    if not isinstance(events, list):
        raise PackageRecordError('invalid package events')
    if events:
        last = events[-1]
        if (not isinstance(last, dict) or
                not all(isinstance(last.get(k), str) for k in ('event', 'state')) or
                not isinstance(last.get('evidence', {}), dict) or
                type(last.get('repeat_count', 1)) is not int):
            raise PackageRecordError('invalid latest package event')
    if p.get('driver') == chief_ingest.DRIVER:
        chief_ingest.validate_record(p)
        return set(), []
    if 'consumer' in p or p.get('state', '').startswith('repair-'):
        return set(), []
    reservations, lanes = set(), []
    external = p.get('driver') == 'external'
    active = p.get('state') not in TERMINAL
    for stage, w in p.get('work_orders', {}).items():
        if not isinstance(w, dict) or ('family' in w and not isinstance(w['family'], str)):
            raise PackageRecordError('invalid work order')
        evidence, job, intent = (w.get(k) for k in ('evidence', 'job', 'intent'))
        if any(value is not None and not isinstance(value, dict) for value in (evidence, job, intent)):
            raise PackageRecordError('invalid work-order job, intent or evidence')
        if active and not external and intent:
            seat = intent.get('seat')
            if not machine or type(seat) is not int:
                raise PackageRecordError('invalid launch intent reservation')
            reservations.add((machine, seat))
        family = w.get('family', p.get('family', 'codex'))
        common = {'package_id': p['package_id'], 'driver': p.get('driver', 'conveyor'), 'stage': stage}
        if external and evidence:
            seats = p.get('seat_pool')
            if not isinstance(seats, list) or not seats:
                raise PackageRecordError('invalid external seat pool')
            lanes.append((seats[0], w.get('job_root'), w.get('job_started_at'),
                          w.get('state'), family, {**evidence, **common, 'job_root': w.get('job_root')}))
        if job:
            seat = job.get('seat')
            lanes.append((seat, job.get('job_id'), job.get('launched_at'),
                          w.get('state'), family, {**(evidence or {}), **common}))
            if active and not external and w.get('state') == 'running':
                if not machine or type(seat) is not int:
                    raise PackageRecordError('invalid running reservation')
                reservations.add((machine, seat))
    output = []
    for seat, job_id, started, state, family, evidence in lanes:
        if (not machine or type(seat) is not int or
                (job_id is not None and not isinstance(job_id, str)) or not isinstance(state, str) or
                type(started) not in (int, float) or not -float('inf') < started < float('inf')):
            raise PackageRecordError('invalid lane snapshot fields')
        output.append({'machine': machine, 'lane': family, 'seat': seat, 'job_id': job_id,
                       'state': state, 'evidence': {**evidence, 'launched_at': started}})
    return reservations, output


def package_record_error(exc):
    """Report a location/error class; never include package JSON or OS paths."""
    if isinstance(exc, json.JSONDecodeError):
        return 'invalid JSON at line %d column %d' % (exc.lineno, exc.colno)
    if isinstance(exc, UnicodeDecodeError):
        return 'invalid UTF-8 at byte %d' % exc.start
    if isinstance(exc, OSError):
        return 'record I/O error (errno %s)' % exc.errno
    if isinstance(exc, RecursionError):
        return 'record JSON nesting too deep'
    if isinstance(exc, PackageRecordError):
        return str(exc)
    return 'invalid JSON value'


def compact_history(path):
    """Publish only a fully written and fsynced suffix, on the same filesystem."""
    try:
        original = path.stat()
        if original.st_size <= HISTORY_MAX_BYTES:
            return
        with open(path, 'rb') as f:
            lines = f.readlines()
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(
                    mode='wb', dir=path.parent, prefix='.history-', suffix='.tmp', delete=False) as f:
                tmp = Path(f.name)
                if os.fstat(f.fileno()).st_gid != original.st_gid:
                    os.fchown(f.fileno(), -1, original.st_gid)
                os.fchmod(f.fileno(), stat.S_IMODE(original.st_mode))
                f.writelines(lines[len(lines) // 2:])
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
            # Persist the directory entry as well as the replacement bytes.
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
    except OSError:
        # A failed compaction is best-effort; the old log is still authoritative
        # until replace, and after replace the published bytes are complete.
        pass



# This is source-reviewed configuration, not a package field or an environment override.
CHIEF_GEN6_HOMES = (('pc', 'seven'), ('pc', 'eight'), ('handheld', 'seven'),
                    ('handheld', 'eight'), ('handheld', 'nine'), ('handheld', 'ten'))
CHIEF_ROLLOUT_PROFILE = {
    # Enablement canary, generation 5 (Five, 2026-11-17): ONE home
    # went operative, Seven on the handheld, under approved
    # receipts (hourly at first, then 7-day validity after
    # conveyor-receipt-age-1); the independent anchor sits in the
    # operator store; policy pins the exact receipts-manifest
    # bytes as serialized by json.dumps(..., sort_keys=True)
    # with default separators. The profile generation stayed 5
    # across receipt re-issues because the live checkpoint binds
    # policy_generation 5, so only the pin moved.
    # Generation 6 (Five, 2026-11-17): the canary widens to six
    # homes. Five reconciled the handheld-Seven checkpoint into
    # this generation (policy_generation 5 -> 6; snapshot,
    # receipt heads, and ring ledger preserved; anchor digest
    # re-issued by the operator), per the design rule that Five
    # explicitly reconciles a policy-mismatched checkpoint; the
    # five new homes start from virgin anchors and sequence-1
    # receipts. pc-nine and pc-ten are HELD OUT: their only
    # stream (smoke-1) maps to the same package_id as the
    # handheld home of the same chief, and the shipped collision
    # guard refuses the second home; the handheld homes carry
    # the real streams. CHIEF_STREAM_INGEST_ENABLED is True and
    # ingest is 'enabled': qualified observations commit records
    # and events for these six homes only. Offers stay in shadow
    # (computed and recorded in the cycle preview, never
    # dispatched or reserved) and can name only Seven/Eight
    # homes in this approved list.
    'ingest': 'enabled',
    'offer': 'shadow',
    # Generation 7 adds the agy preview while retaining gen-6 checkpoint authority.
    'homes': (*CHIEF_GEN6_HOMES, chief_ingest.AGY_HOME),
    'home_overrides': {**{home: {'generation': 6} for home in CHIEF_GEN6_HOMES},
                       chief_ingest.AGY_HOME: {'ingest': 'shadow'}},
    'policy': 'd5bb3fc419c8432655b31757969a3ddb81086d1ae548e4fd8717e72b982b1e72',
    'generation': 7,
}
CHIEF_OPERATOR_ROOT = Path('/pilot/chief-ingest-operator')
_CHIEF_BYTES = 2 * 1024 * 1024
_CHIEF_EVENT_LIMIT = 24
_CHIEF_RETRY_LIMIT = 4
_CHIEF_PASS_SECONDS = 4.0
_CHIEF_CHECKPOINT_AGE = 86400
_CHIEF_RECEIPT_AGE = 604800


def _chief_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _chief_sha(obj):
    return hashlib.sha256(_chief_json(obj)).hexdigest()


def _chief_hex(value):
    return isinstance(value, str) and re.fullmatch(r'[a-f0-9]{64}', value) is not None


def _chief_profile(raw):
    required = {'ingest', 'offer', 'homes', 'policy'}
    if (not isinstance(raw, dict) or not required <= set(raw)
            or set(raw) - (required | {'generation', 'home_overrides'})):
        return None
    generation = raw.get('generation', 1)
    if type(generation) is not int or generation < 1:
        return None
    if any(raw[k] not in ('disabled', 'shadow', 'enabled') for k in ('ingest', 'offer')):
        return None
    if not _chief_hex(raw['policy']):
        return None
    homes = raw['homes']
    if (type(homes) not in (tuple, list) or len(homes) > len(chief_ingest.HOMES)
            or any(type(h) not in (tuple, list) or len(h) != 2
                   or any(type(x) is not str for x in h) or tuple(h) not in chief_ingest.HOMES
                   for h in homes)):
        return None
    homes = tuple(map(tuple, homes))
    if len(set(homes)) != len(homes):
        return None
    overrides = raw.get('home_overrides', {})
    if type(overrides) is not dict:
        return None
    for home, override in overrides.items():
        if (home not in homes or type(override) is not dict
                or set(override) - {'ingest', 'generation'}
                or override.get('ingest', raw['ingest']) not in ('shadow', 'enabled')
                or type(override.get('generation', generation)) is not int
                or not 1 <= override.get('generation', generation) <= generation):
            return None
    return {**raw, 'homes': homes, 'generation': generation, 'home_overrides': overrides}


def _chief_unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('duplicate chief authority field')
        result[key] = value
    return result


def _chief_read_json(path, *, private=False):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as src:
        st = os.fstat(src.fileno())
        if (not stat.S_ISREG(st.st_mode) or st.st_size > _CHIEF_BYTES
                or (private and (st.st_uid not in (0, os.geteuid()) or st.st_mode & 0o022))):
            raise ValueError('unsafe chief authority file')
        raw = src.read(_CHIEF_BYTES + 1)
        end = os.fstat(src.fileno())
        named = path.lstat()
        def identity(s):
            return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns
        if len(raw) > _CHIEF_BYTES or identity(st) != identity(end) or identity(st) != identity(named):
            raise ValueError('unstable chief authority file')
    def bad_number(_):
        raise ValueError('invalid chief authority number')
    return json.loads(raw, object_pairs_hook=_chief_unique, parse_constant=bad_number), raw


def _chief_private_dir(path):
    if path.resolve(strict=True) != path or any(
            not stat.S_ISDIR(p.stat().st_mode) or p.stat().st_mode & 0o022
            or p.stat().st_uid not in (0, os.geteuid())
            for p in (path, *path.parents) if p != Path(path.anchor) and p != Path('/tmp')):
        raise ValueError('unsafe chief authority directory')


def _chief_operator_inputs(profile):
    location = CHIEF_OPERATOR_ROOT
    if location == ROOT or ROOT in location.parents or location in ROOT.parents:
        raise ValueError('chief receipt storage is not independent')
    _chief_private_dir(location)
    manifest, raw = _chief_read_json(location / 'receipts.json', private=True)
    if (hashlib.sha256(raw).hexdigest() != profile['policy'] or type(manifest) is not dict
            or set(manifest) != {'schema', 'receipts'} or manifest['schema'] != 1
            or type(manifest['receipts']) is not list or len(manifest['receipts']) > 256):
        raise ValueError('chief receipt policy mismatch')
    receipts = {}
    for row in manifest['receipts']:
        if type(row) is not dict:
            raise ValueError('invalid chief receipt shape')
        machine, chief, stream = (row.get(k) for k in ('machine', 'chief', 'stream'))
        if (type(machine) is not str or type(chief) is not str or type(stream) is not str
                or (machine, chief) not in chief_ingest.HOMES
                or re.fullmatch(r'[A-Za-z0-9_-]{1,60}', stream) is None):
            raise ValueError('invalid chief receipt scope')
        key = (machine, chief, stream)
        if key in receipts:
            raise ValueError('ambiguous chief receipt')
        receipts[key] = row
    return receipts, location


def _chief_observation(raw, machine, chief, *, enforce_limits=True):
    home, key = chief_ingest.HOMES[machine, chief]
    if len(_chief_json(raw)) > _CHIEF_BYTES // 2:
        raise ValueError('chief snapshot byte limit')
    parse = chief_ingest._agy_rows if (machine, chief) == chief_ingest.AGY_HOME else chief_ingest._rows
    snap = parse(raw, home, key)
    rows = tuple(snap[k] for k in ('running', 'launches', 'reports'))
    streams = sorted({r['stream'] for items in rows for r in items.values()})
    if enforce_limits and len(streams) > 32:
        raise ValueError('chief snapshot stream limit')
    out = []
    for stream in streams:
        obs = [{k: r for k, r in page.items() if r['stream'] == stream} for page in rows]
        reports = sorted((row['mark'][0], path, row) for path, row in obs[2].items())
        report = None
        if reports:
            _, path, row = reports[-1]
            report = {'path': path, 'sha256': row['mark'][2], 'status': row['status']}
        out.append((stream, {'machine': machine, 'chief': chief, 'home': home, 'stream': stream,
                             'package_id': chief_ingest._id(chief, stream),
                             'state_mark': snap['state_mark'], 'launches_mark': snap['launches_mark'],
                             'report': report, 'projection_digest': _chief_sha([obs, snap['posture']])}))
    return snap, tuple(out)


def _chief_receipt(receipt, proof, previous, now):
    if (type(receipt) is not dict or set(receipt) != (set(proof) | {'sequence', 'predecessor', 'issued_at', 'expires_at'})
            or any(receipt[k] != val for k, val in proof.items())
            or any(type(receipt[k]) is not int for k in ('sequence', 'issued_at', 'expires_at'))
            or not 0 < receipt['issued_at'] <= now < receipt['expires_at']
            or receipt['expires_at'] - receipt['issued_at'] > _CHIEF_RECEIPT_AGE):
        raise ValueError('chief observation receipt unavailable or unqualified')
    fingerprint = _chief_sha(receipt)
    previous = previous or {'sequence': 0, 'digest': None}
    if fingerprint == previous['digest']:
        return previous
    if (receipt['sequence'] != previous['sequence'] + 1
            or receipt['predecessor'] != previous['digest']):
        raise ValueError('chief observation sequence replay or rollback')
    return {'sequence': receipt['sequence'], 'digest': fingerprint}


def _chief_write(path, value):
    # Each version is written once, fully synced, before making it the named file.
    if len(_chief_json(value)) > _CHIEF_BYTES // 2:
        raise ValueError('chief durable state exceeds bound')
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.chief-txn-', delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(_chief_json(value) + b'\n')
            f.flush()
            os.fsync(f.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _chief_load_checkpoint(location, label, profile, now, *, preview=False):
    path = ROOT / ('chief-checkpoint-' + label + '.json')
    anchor = location / ('anchor-' + label + '.json')
    initial = {'generation': 0, 'digest': None}
    try:
        held, _ = _chief_read_json(anchor, private=True)
    except FileNotFoundError:
        if not preview:
            raise ValueError('chief independent initialization anchor missing')
        held = initial
    if type(held) is not dict or set(held) - (set(initial) | {'rings', 'authorized_rings'}) or not set(initial) <= set(held):
        raise ValueError('chief independent checkpoint anchor invalid')
    try:
        saved, _ = _chief_read_json(path)
    except FileNotFoundError:
        if held == initial:
            return path, anchor, None
        raise ValueError('chief checkpoint missing after initialization')
    if ({k: held[k] for k in initial} != {'generation': saved['generation'], 'digest': _chief_sha(saved)}
            or saved['generation'] < 1 or saved['home'] != label
            or (profile is not None and saved['policy_generation'] != profile['generation'])
            or type(saved['at']) is not int or not 0 <= now - saved['at'] <= _CHIEF_CHECKPOINT_AGE):
        raise ValueError('chief checkpoint stale, corrupt, or rolled back')
    return path, anchor, saved


def _chief_project(machine, chief, old, snapshot, packages, now, *, enforce_limits=True):
    # Project against copies only. Apply cannot mutate the live record list or
    # emit until the complete home has been checked against its receipt.
    home, _ = chief_ingest.HOMES[machine, chief]
    streams = {r['stream'] for k in ('running', 'launches', 'reports') for r in snapshot[k].values()}
    streams.update(r['stream'] for r in (old or {}).get('running', {}).values())
    identities = {chief_ingest._id(chief, stream) for stream in streams}
    records = {p['package_id']: json.loads(_chief_json(p)) for p in packages
               if p['package_id'] in identities}
    prepared = []
    def capture(rec, state, name, **detail):
        if enforce_limits and len(prepared) >= _CHIEF_EVENT_LIMIT:
            raise ValueError('chief event budget exhausted')
        previous = rec.get('state', 'queued')
        ev = {'ts': now, 'event': name, 'previous_state': previous, 'state': state,
              'package_id': rec['package_id'], 'evidence': detail, 'repeat_count': 1}
        ev['event_id'] = rec['package_id'] + ':' + str(len(rec.get('events', [])) + 1)
        rec.update(previous_state=previous, state=state, state_changed_at=now, updated_at=now,
                   last_event_id=ev['event_id'])
        rec.setdefault('events', []).append(ev)
        prepared.append((rec['package_id'], ev))
    chief_ingest._apply(machine, chief, old, snapshot, records, capture, lambda: now)
    for pid, _ in prepared:
        chief_ingest.validate_record(records[pid])
    return records, prepared


def _chief_finish_checkpoint(path, anchor, saved):
    # Preserve the independent, protected last-good version until all package
    # snapshot replacements and the new materialized checkpoint are durable.
    held, _ = _chief_read_json(anchor, private=True)
    authorized = {**held.get('authorized_rings', {}), **saved['new_ring_authorities']}
    if len(authorized) > 2048:
        raise ValueError('chief ring authority store full')
    _chief_write(path, saved)
    _chief_write(anchor, {'generation': saved['generation'], 'digest': _chief_sha(saved),
                          'rings': held.get('rings', {}), 'authorized_rings': authorized})


def _chief_recover(label, path, anchor, saved, indexed, deadline, monotonic):
    journal = anchor.with_name('pending-' + label + '.json')
    try:
        plan, _ = _chief_read_json(journal, private=True)
    except FileNotFoundError:
        return saved
    desired = plan['after']
    before = plan['before']
    if desired['home'] != label or plan['policy_generation'] != desired['policy_generation']:
        raise ValueError('chief journal policy scope mismatch')
    before_sha = _chief_sha(before) if before is not None else None
    after_sha = _chief_sha(desired)
    held, _ = _chief_read_json(anchor, private=True)
    allowed = ({'generation': before['generation'] if before else 0, 'digest': before_sha},
               {'generation': desired['generation'], 'digest': after_sha})
    if (type(plan['rows']) is not list or len(plan['rows']) > _CHIEF_EVENT_LIMIT
            or desired['generation'] != (before['generation'] if before else 0) + 1
            or {k: held[k] for k in ('generation', 'digest')} not in allowed):
        raise ValueError('chief journal generation mismatch')
    # Never recreate a missing initialized checkpoint. Only an exact known
    # prior or exact prepared successor qualifies for repeat reconciliation.
    try:
        checkpoint, _ = _chief_read_json(path)
    except FileNotFoundError:
        if before is not None or {k: held[k] for k in ('generation', 'digest')} != allowed[0]:
            raise ValueError('chief checkpoint missing after initialization')
        checkpoint = None
    if checkpoint not in (before, desired):
        raise ValueError('chief journal checkpoint differs')
    for row in plan['rows']:
        if monotonic() >= deadline:
            raise TimeoutError('chief journal continuation pending')
        record = row['record']
        chief_ingest.validate_record(record)
        pid = record['package_id']
        target = ROOT / 'packages' / (pid + '.json')
        try:
            current, _ = _chief_read_json(target)
        except FileNotFoundError:
            current = None
        if current != record:
            if (_chief_sha(current) if current is not None else None) != row['prior']:
                raise ValueError('chief package changed during journal recovery')
            _chief_write(target, record)
        indexed[pid] = record
    if monotonic() >= deadline:
        raise TimeoutError('chief journal continuation pending')
    if before is not None:
        _chief_write(anchor.with_name('trusted-prior-' + label + '.json'), before)
    _chief_finish_checkpoint(path, anchor, desired)
    # Cleanup only this known completed runtime journal. Archived checkpoint and
    # settled records are never removed by rollout, even during rollback.
    journal.unlink()
    return desired


def _chief_quarantine(location, label, checkpoint, anchor):
    # Do not overwrite/move source state or restore an older copy on refusal.
    # Preserve the suspect small file byte-for-byte for operator reconciliation.
    observation = {'status': 'held'}
    for name, path in (('checkpoint', checkpoint), ('anchor', anchor)):
        try:
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
                st = os.fstat(f.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_size > 128 * 1024:
                    raise ValueError('unavailable quarantine bytes')
                raw = f.read(128 * 1024 + 1)
                if len(raw) > 128 * 1024:
                    raise ValueError('unavailable quarantine bytes')
            observation[name] = {'sha256': hashlib.sha256(raw).hexdigest(),
                                 'bytes_b64': base64.b64encode(raw).decode('ascii')}
        except (OSError, ValueError):
            observation[name] = 'unavailable'
    try:
        _chief_write(location / ('quarantine-' + label + '.json'), observation)
    except (OSError, ValueError):
        pass  # Never remove protected state to clear quarantine or force recovery.


def _chief_checkpoint_paths(location, label):
    return (ROOT / ('chief-checkpoint-' + label + '.json'),
            location / ('anchor-' + label + '.json'))


def _chief_commit(label, path, anchor, saved, desired, records, events, indexed, deadline, monotonic):
    journal = anchor.with_name('pending-' + label + '.json')
    if journal.exists():
        raise ValueError('chief journal already pending')
    held, _ = _chief_read_json(anchor, private=True)
    if len(set(held.get('authorized_rings', {})) | set(desired['new_ring_authorities'])) > 2048:
        raise ValueError('chief ring authority store full')
    rows = []
    for pid in dict.fromkeys(pid for pid, _ in events):
        old = indexed.get(pid)
        rows.append({'record': records[pid], 'prior': _chief_sha(old) if old is not None else None})
    _chief_write(journal, {'before': saved, 'after': desired, 'rows': rows,
                           'policy_generation': desired['policy_generation']})
    return _chief_recover(label, path, anchor, saved, indexed, deadline, monotonic)


def _chief_log_identity(answer):
    value = answer.get('identity')
    if (type(value) is not list or len(value) != 4 or any(type(i) is not int or i < 0 for i in value[:3])
            or not _chief_hex(value[3])):
        raise ValueError('chief ring identity unavailable')
    return value


def _chief_ring_authority(event):
    info = event['evidence']
    return _chief_sha([event['event_id'], info['chief_ring'], info.get('chief_ring_log')])


def _chief_admit_close(record, ev):
    # ops.py's authorized, serialized close calls this after committing the
    # event but before transport. A queue row by itself is not a ring receipt.
    machine, chief = record['machine'], record['chief']
    label = machine + '-' + chief
    location = CHIEF_OPERATOR_ROOT
    _chief_private_dir(location)
    _, anchor, saved = _chief_load_checkpoint(location, label, None, int(time.time()))
    if saved is None or ev['state'] not in chief_ingest.SETTLED or not ev['event'].startswith('operator-'):
        raise ValueError('chief close authorization unavailable')
    stream = Path(record['work_dir']).name
    if saved['operative_reports'].get(stream) != record['chief_report']:
        raise ValueError('chief close report not independently approved')
    held, _ = _chief_read_json(anchor, private=True)
    authorizations = held.setdefault('authorized_rings', {})
    if len(authorizations) >= 2048:
        raise ValueError('chief ring authority store full')
    authorizations[ev['event_id']] = _chief_ring_authority(ev)
    _chief_write(anchor, held)


chief_ingest._controller_admit_close = _chief_admit_close


def _chief_rings(location, label, indexed, machine, chief, transport, errors, deadline, monotonic, retry_left):
    # Protect acknowledgements separately from the mutable watcher log, which
    # cannot tell us about a consumed line once rotated.
    ledger_path = location / ('anchor-' + label + '.json')
    anchor, _ = _chief_read_json(ledger_path, private=True)
    ledger = anchor.setdefault('rings', {})
    if not isinstance(ledger, dict) or len(ledger) > 2048:
        raise ValueError('chief ring ledger invalid or full')
    for p in indexed.values():
        if monotonic() >= deadline or retry_left <= 0:
            break
        if p.get('driver') != chief_ingest.DRIVER or (p.get('machine'), p.get('chief')) != (machine, chief):
            continue
        for ev in p.get('events', []):
            if monotonic() >= deadline or retry_left <= 0:
                break
            info = ev.get('evidence', {})
            ring, eid = info.get('chief_ring'), ev['event_id']
            if not ring or not p.get('chief_observation_policy'):
                continue
            try:
                request = chief_ingest._verified_ring(p, ring)
                if anchor.get('authorized_rings', {}).get(eid) != _chief_ring_authority(ev):
                    raise ValueError('chief ring lacks protected authority')
                prior = ledger.get(eid)
                if prior and prior['digest'] != _chief_sha(request):
                    raise ValueError('chief ring identity changed')
                if prior and prior['acked'] is True:
                    continue
                retry_left -= 1
                if prior is None:
                    identity = info.get('chief_ring_log')
                    if identity is None:
                        # Operator-close with an unknown original log cannot
                        # be safely redispatched automatically.
                        raise ValueError('chief ring original log identity unavailable')
                    else:
                        identity = _chief_log_identity({'identity': identity})
                    prior = {'digest': _chief_sha(request), 'identity': identity, 'acked': False}
                    ledger[eid] = prior
                    _chief_write(ledger_path, anchor)
                if monotonic() >= deadline:
                    break
                result = transport({**request, 'bounded': True, 'phase': 'append', 'identity': prior['identity']})
                if result.get('appended') is not True:
                    raise ValueError('chief ring append unconfirmed')
                prior['acked'] = True
                _chief_write(ledger_path, anchor)
            except (OSError, ValueError, KeyError, TypeError, RuntimeError, RecursionError):
                errors['ring-' + eid] = 'chief ring still pending; no new log identity'
    return retry_left


_CHIEF_COLLECTION = {}
_CHIEF_PAGE_SIZE = 65536


def _chief_collect(profile, machine, chief, transport, deadline, monotonic):
    # Incomplete bounded pages carry no authority and never update the live
    # checkpoint. A different source digest invalidates the whole accumulator.
    key = (profile['ingest'], profile['policy'], machine, chief)
    for other in tuple(_CHIEF_COLLECTION):
        if other[:1] == key[:1] and other[2:] == key[2:] and other != key:
            del _CHIEF_COLLECTION[other]
    state = _CHIEF_COLLECTION.get(key)
    while monotonic() < deadline:
        page = 0 if state is None else len(state[2]) // _CHIEF_PAGE_SIZE
        answer = transport({'op': 'chief-stream-read', 'machine': machine, 'chief': chief,
                            'bounded': True, 'page': page})
        if monotonic() >= deadline:
            return None
        if 'snapshot' in answer and page == 0:
            return answer['snapshot']
        try:
            digest, total = answer['sha256'], answer['total']
            if (answer['page'] != page or not _chief_hex(digest) or type(total) is not int
                    or not page * _CHIEF_PAGE_SIZE < total <= _CHIEF_PAGE_SIZE * 16
                    or type(answer['data']) is not str or len(answer['data']) > 87400):
                raise ValueError('invalid chief source page')
            payload = base64.b64decode(answer['data'], validate=True)
            if len(payload) != min(_CHIEF_PAGE_SIZE, total - page * _CHIEF_PAGE_SIZE):
                raise ValueError('incomplete chief source page')
            if state is not None and state[:2] != (digest, total):
                raise ValueError('chief source changed during continuation')
        except (KeyError, ValueError, TypeError):
            _CHIEF_COLLECTION.pop(key, None)
            raise
        buffer = (state[2] if state else b'') + payload
        if len(buffer) == total:
            _CHIEF_COLLECTION.pop(key, None)
            if hashlib.sha256(buffer).hexdigest() != digest:
                raise ValueError('chief source continuation digest mismatch')
            return json.loads(buffer, object_pairs_hook=_chief_unique)
        state = _CHIEF_COLLECTION[key] = (digest, total, buffer)
    return None


def run_chief_rollout(packages, errors, *, profile, transport=None, now=None, monotonic=None):
    profile = _chief_profile(profile)
    diagnostics = []
    if profile is None or not profile['homes'] or profile['ingest'] == 'disabled':
        return diagnostics
    shadow_only = profile['ingest'] == 'shadow' and all(
        override.get('ingest', 'shadow') == 'shadow' for override in profile['home_overrides'].values())
    transport = transport or remote
    now = int(time.time() if now is None else now)
    monotonic = monotonic or time.monotonic
    deadline = monotonic() + _CHIEF_PASS_SECONDS
    try:
        receipts, location = _chief_operator_inputs(profile)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        if not shadow_only:
            errors['chief-ingest'] = 'chief protected receipt policy unavailable'
            return diagnostics
        receipts, location = {}, CHIEF_OPERATOR_ROOT
    if not shadow_only and (ROOT / 'chief-ingest.json').exists():
        errors['chief-ingest'] = 'legacy chief watermark requires operator reconciliation'
        return diagnostics
    indexed = {p['package_id']: p for p in packages}
    selected = list(profile['homes'])
    if selected:
        start = (now // 10) % len(selected)  # rotate bounded collection; never prioritize ingestion above drive
        selected = selected[start:] + selected[:start]
    retry_left = _CHIEF_RETRY_LIMIT
    event_left = _CHIEF_EVENT_LIMIT
    for machine, chief in selected:
        if monotonic() >= deadline:
            break
        label = machine + '-' + chief
        home_profile = {**profile, **profile['home_overrides'].get((machine, chief), {})}
        preview = home_profile['ingest'] == 'shadow'
        # Agy shadow replays retained finishes without advancing a checkpoint.
        agy_preview = preview and (machine, chief) == chief_ingest.AGY_HOME
        if event_left <= 0 and not agy_preview:
            continue
        tok = _CHIEF_RPC_DEADLINE.set(deadline)
        try:
            path, anchor = _chief_checkpoint_paths(location, label)
            pending = anchor.with_name('pending-' + label + '.json')
            try:
                if not preview and pending.exists():
                    journal, _ = _chief_read_json(pending, private=True)
                    if journal['policy_generation'] != home_profile['generation']:
                        raise ValueError('chief pending journal policy mismatch')
                    _chief_recover(label, path, anchor, None, indexed, deadline, monotonic)
                path, anchor, saved = _chief_load_checkpoint(location, label, home_profile, now, preview=preview)
            except (OSError, ValueError, KeyError, TypeError, RecursionError):
                if not preview and monotonic() < deadline:
                    _chief_quarantine(location, label, path, anchor)
                raise
            raw = _chief_collect(home_profile, machine, chief, transport, deadline, monotonic)
            if raw is None:
                raise TimeoutError('chief source continuation pending')
            snap, proofs = _chief_observation(raw, machine, chief, enforce_limits=not agy_preview)
            old = saved['snapshot'] if saved else None
            recent = saved['receipts'] if saved else {}
            records, planned = _chief_project(machine, chief, old, snap, indexed.values(), now,
                                              enforce_limits=not agy_preview)
            projected = {pid: records[pid]['state'] for pid, _ in planned}
            rings = [e['evidence']['chief_ring'] for _, e in planned if 'chief_ring' in e['evidence']]
            qualified, unqualified = dict(recent), 0
            for stream, proof in proofs:
                key = machine, chief, stream
                try:
                    qualified[stream] = _chief_receipt(receipts.get(key), proof, recent.get(stream), now)
                except ValueError:
                    unqualified += 1
            diag = {'home': label, 'records': projected, 'rings': rings, 'unqualified': unqualified}
            if preview:
                if 'skipped' in raw:
                    skipped = raw['skipped']
                    diag['skipped'] = skipped
                    diag['skipped_counts'] = {kind: len(skipped[kind]) for kind in ('reports', 'launches')}
                    invalid_dirs = len(skipped.get('launches_invalid_dir', ()))
                    diag['skipped_launches_by_reason'] = {
                        'format': diag['skipped_counts']['launches'] - invalid_dirs,
                        'invalid_dir': invalid_dirs,
                    }
                diagnostics.append(diag)
                continue
            if not proofs and planned:
                unqualified += 1
            if set(projected) - {proof['package_id'] for _, proof in proofs}:
                unqualified += 1
            if unqualified:
                errors['chief-' + label] = 'chief observation receipt unavailable or unqualified'
            elif old != snap or recent != qualified:
                if len(planned) > event_left or monotonic() >= deadline:
                    raise TimeoutError('chief durable event budget pending')
                for pid in projected:
                    records[pid]['chief_observation_policy'] = profile['policy']
                for _, ev in planned:
                    evidence = ev['evidence']
                    if 'chief_ring' not in evidence:
                        continue
                    if monotonic() >= deadline:
                        raise TimeoutError('chief ring qualification budget pending')
                    request = evidence['chief_ring']
                    try:
                        evidence['chief_ring_log'] = _chief_log_identity(transport(
                            {**request, 'bounded': True, 'phase': 'identify'}))
                    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
                        evidence['chief_ring_log'] = None
                desired = {'generation': (saved['generation'] if saved else 0) + 1,
                           'home': label, 'policy_generation': home_profile['generation'], 'at': now, 'snapshot': snap, 'receipts': qualified,
                           'operative_reports': {stream: proof['report']['path'] for stream, proof in proofs
                                                 if proof['report'] is not None},
                           'new_ring_authorities': {ev['event_id']: _chief_ring_authority(ev)
                                                    for _, ev in planned if 'chief_ring' in ev['evidence']}}
                saved = _chief_commit(label, path, anchor, saved, desired, records, planned, indexed,
                                      deadline, monotonic)
                event_left -= len(planned)
            if saved is not None:
                retry_left = _chief_rings(location, label, indexed, machine, chief, transport,
                                          errors, deadline, monotonic, retry_left)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, RecursionError):
            errors['chief-' + label] = 'chief guarded ingest unavailable; checkpoint retained'
        finally:
            _CHIEF_RPC_DEADLINE.reset(tok)
    if not shadow_only:
        packages[:] = indexed.values()
    return diagnostics


def cycle(trigger=None):
    profile = _chief_profile(CHIEF_ROLLOUT_PROFILE)
    selected_offer = CHIEF_OFFER_MODE if profile is not None and profile['offer'] == CHIEF_OFFER_MODE else 'disabled'
    allowed_homes = profile['homes'] if profile is not None else ()
    offer_preview = []
    preview_deadline = time.monotonic() + _CHIEF_PASS_SECONDS if selected_offer == 'shadow' else None
    def offer_transport(request):
        if preview_deadline is None:
            return remote(request)
        if time.monotonic() >= preview_deadline:
            return {'ok': False}
        token = _CHIEF_RPC_DEADLINE.set(preview_deadline)
        try:
            return remote(request)
        finally:
            _CHIEF_RPC_DEADLINE.reset(token)
    os.umask(0o007)  # Pilot writers must share a group; preserve group access.
    (ROOT / 'packages').mkdir(parents=True, exist_ok=True)
    with open(ROOT / 'drive.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        loaded, errors, reserved = [], {}, set()
        for path in sorted((ROOT / 'packages').glob('*.json')):
            try:
                p = json.loads(path.read_text(encoding='utf-8'))
                reservations, package_lanes = package_cycle_data(path, p)
            except (OSError, ValueError, RecursionError) as exc:
                errors[path.name] = package_record_error(exc)
                continue
            reserved.update(reservations)
            loaded.append((path, p, package_lanes))
        half_open_driven, packages, lanes = set(), [], []
        loaded.sort(key=lambda row: not pending_grade_launch(row[1]))
        for path, p, old_lanes in loaded:
            packages.append(p)
            lanes.extend(old_lanes)
            if 'consumer' in p:
                if p.get('consumer') == 'six' and p.get('state') in SIX_OPEN:
                    try:
                        six_observe(p, now=time.time())
                    except (OSError, TypeError, ValueError, KeyError) as exc:
                        errors[path.name] = package_record_error(exc)
                continue
            if p.get('state', '').startswith('repair-'):
                continue
            if p.get('driver', 'conveyor') not in DRIVEN:
                continue
            machine = p.get('machine')
            if not ROUTE_ENABLED.get(machine, True) or machine in half_open_driven:
                continue
            opened = BREAKER.get(machine, {}).get('opened_at')
            half_open = opened is not None
            if half_open:
                if time.time() - opened < BREAKER_COOLDOWN_SECONDS:
                    continue
                half_open_driven.add(machine)
            transport_failed = False
            admission_held = False
            priority = _PENDING_GRADES.set(any(pending_grade_launch(row[1]) for row in loaded))
            try:
                handled = chief_pre_drive(p, mode=selected_offer, admission=admission_decision,
                                          transport=offer_transport, emit=event, park=block, now=time.time(),
                                          allowed_homes=allowed_homes,
                                          diagnostics=offer_preview if len(offer_preview) < 24 else None)
                admission_held = handled or drive(p, reserved) is _ADMISSION_HELD
            except Exception as e:
                if isinstance(e, TransportError):
                    transport_failed = True
                    if half_open:
                        # Also works for callers stubbing remote() at the seam.
                        BREAKER[machine] = {'failures': max(BREAKER_FAILURE_THRESHOLD,
                            BREAKER.get(machine, {}).get('failures', 0)), 'opened_at': time.time()}
                # Unknown transport outcomes stay in place. Reconcile the same attempt ID.
                p['probe_error'] = str(e)[:240]
                try:
                    event(p, p.get('state', 'queued'), 'transport-unknown', reason=p['probe_error'])
                except OSError as exc:
                    errors[path.name] = package_record_error(exc)
                    packages.pop()
                    if old_lanes:
                        del lanes[-len(old_lanes):]
                    continue
            finally:
                _PENDING_GRADES.reset(priority)
            if half_open and not transport_failed and not admission_held:
                breaker_success(machine)
            try:
                reservations, package_lanes = package_cycle_data(path, p)
                atomic(path, p)
            except (OSError, PackageRecordError) as exc:
                errors[path.name] = package_record_error(exc)
                packages.pop()
                if old_lanes:
                    del lanes[-len(old_lanes):]
                continue
            reserved.update(reservations)
            if old_lanes:
                del lanes[-len(old_lanes):]
            lanes.extend(package_lanes)
        ingest_preview = []
        if profile and (profile['ingest'] == 'shadow' or
                        (CHIEF_STREAM_INGEST_ENABLED is True and profile['ingest'] == 'enabled')):
            ingest_preview = run_chief_rollout(packages, errors, profile=profile)
        latest = {}
        for lane in lanes:
            key = (lane['machine'], lane['lane'], lane['seat'])
            if key not in latest or lane['evidence']['launched_at'] > latest[key]['evidence']['launched_at']:
                latest[key] = lane
        lanes = list(latest.values())
        doc = {'probed_at': time.time(), 'probe': 'windmill conveyor v1', 'lanes': lanes,
               'packages': {p['package_id']: p for p in packages}}
        if errors:
            doc['package_errors'] = errors
        atomic(ROOT / 'state-latest.json', doc)
        # Separate report, same shadow shape. The observe-only shadow remains untouched.
        atomic(Path('/shadow/conveyor-latest.json'), doc)
        history = ROOT / 'history.jsonl'
        with open(history, 'a') as f:
            # A cycle fired by a ring names its trigger in the cycle record;
            # an untriggered cycle keeps the exact historical line shape.
            line = {'ts': doc['probed_at'], 'lanes': {l['machine'] + '/' + l['lane'] + '/seat%d' % l['seat']: {'job': l['job_id'], 'state': l['state']} for l in lanes}}
            if trigger is not None:
                line['trigger'] = trigger
            f.write(json.dumps(line) + '\n')
            f.flush()
            os.fsync(f.fileno())
        compact_history(history)
        result = {'packages': {p['package_id']: p.get('state', 'queued') for p in packages}, 'probed_at': doc['probed_at']}
        if errors:
            result['package_errors'] = errors
        if trigger is not None:
            result['trigger'] = trigger
        if offer_preview or ingest_preview:
            result['chief_preview'] = {'offers': offer_preview, 'ingest': ingest_preview}
        return result


def main(run_seconds: int = 0, trigger: dict = None):
    end = time.monotonic() + run_seconds
    while True:
        result = cycle(trigger)
        trigger = None
        if time.monotonic() >= end:
            return result
        time.sleep(10)
