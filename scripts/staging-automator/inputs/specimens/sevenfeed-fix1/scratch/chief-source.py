"""Observe the staged chief charter through the existing conveyor cycle/remote route."""
import base64
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import time

DRIVER = 'chief-stream'
HOMES = {
    ('pc','seven'):('/home/bazzite/chief','pc'),
    ('pc','eight'):('/home/bazzite/chief-eight','eight'),
    ('pc','nine'):('/home/bazzite/chief-nine','nine'),
    ('pc','ten'):('/home/bazzite/chief-ten','ten'),
    ('handheld','seven'):('/home/bazzite/chief-seven','seven'),
    ('handheld','eight'):('/home/bazzite/chief','handheld'),
    ('handheld','nine'):('/home/bazzite/chief-nine','nine'),
    ('handheld','ten'):('/home/bazzite/chief-ten','ten'),
}
RING_LOG = {'pc':'/home/bazzite/.local/state/doorbell/ring.log',
            'handheld':'/var/log/doorbell/ring.log'}
STATES = {'building','built','blocked','accepted','rejected','cancelled'}
SETTLED = {'accepted','rejected','cancelled'}
REPORT = re.compile(r'CHIEF-REPORT[A-Za-z0-9_.-]*\Z')
OPERATIVE = re.compile(r'STREAM [^:\r\n]+: (COMPLETE|PARTIAL|BLOCKED)\Z')
SLUG = re.compile(r'[A-Za-z0-9_-]+\Z')
LIMIT = 8 * 1024 * 1024


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def _stream(home, value):
    if type(value) is not str:
        raise ValueError('invalid chief stream path')
    p = Path(value)
    if str(p) != value or p.parent != Path(home) or not SLUG.fullmatch(p.name):
        raise ValueError('invalid chief stream path')
    return p.name


def _report_path(home, stream, path):
    if type(path) is not str:
        raise ValueError('invalid chief report path')
    p = Path(path)
    if str(p) != path or _stream(home, str(p.parent)) != stream or not REPORT.fullmatch(p.name):
        raise ValueError('invalid chief report path')
    return path


def _read(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        before = os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError('chief source is not regular')
        raw = f.read(LIMIT + 1)
        after = os.fstat(f.fileno())
    a, b, c = before, after, path.lstat()
    if len(raw) > LIMIT or not (
            (a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns) ==
            (b.st_dev,b.st_ino,b.st_size,b.st_mtime_ns) ==
            (c.st_dev,c.st_ino,c.st_size,c.st_mtime_ns)):
        raise ValueError('chief source changed during read')
    return raw.decode('utf-8'), [a.st_mtime_ns, a.st_size, hashlib.sha256(raw).hexdigest()]


def _matches_source_pin(path):
    # Admit only the platform alias, never a redirect within a chief home
    # or the watcher-log path. A prefix allows the same topology in fixtures.
    try:
        actual = path.resolve(strict=True)
        if actual == path:
            return True
        for parent in path.parents:
            if parent.name != 'home' or path.relative_to(parent).parts[:1] != ('bazzite',):
                continue
            canonical = parent.parent / 'var' / 'home'
            return (parent.is_symlink() and parent.resolve(strict=True) == canonical
                    and actual == canonical / path.relative_to(parent))
    except (OSError, RuntimeError):
        pass
    return False


def _collect_launch_rows(data, home, key, running, step):
    """Project operative rows and return skipped line identities and the invalid-dir subset."""
    if data and not data.endswith(b'\n'):
        raise ValueError('incomplete chief launches')
    required = ('seat','unit','chief','ts','pool_at_launch','model','dir')
    allowed = ('default','read-only','workspace-write','danger-full-access')
    rows, skipped, invalid_dirs = [], [], []
    seen, seen_sandboxes, diverted = {}, {}, {}
    for number, line in enumerate(data.split(b'\n')[:-1], 1):
        if step is not None:
            step()
        line = line.removesuffix(b'\r')
        if not line:
            continue
        row = _bounded_json(line.decode('utf-8'))
        if type(row) is not dict or any(k not in row for k in required):
            raise ValueError('invalid chief launch row')
        seat, ident, model = row['seat'], row['unit'], row['model']
        if (type(seat) is not int or seat < 1 or type(ident) is not str
                or not re.fullmatch(r'chief-' + key + r'-s' + str(seat) + r'-\d{8}-\d{6}', ident)
                or row['chief'] != key or not _finite(row['ts']) or not _finite(row['pool_at_launch'])
                or type(model) is not str or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', model)):
            raise ValueError('invalid chief launch row')
        path = row['dir']
        if type(path) is not str:
            raise ValueError('invalid chief stream path')
        known = {k: row[k] for k in required}
        if ident in seen and seen[ident] != known:
            raise ValueError('conflicting chief launch identity')
        seen[ident] = known
        has_sandbox = 'sandbox' in row
        if has_sandbox:
            sandbox = row['sandbox']
            if sandbox not in allowed:
                raise ValueError('invalid chief launch model or sandbox')
            if ident in seen_sandboxes and seen_sandboxes[ident] != sandbox:
                raise ValueError('conflicting chief launch identity')
            seen_sandboxes[ident] = sandbox
        invalid_dir = False
        try:
            _stream(home, path)
        except ValueError:
            invalid_dir = True
        if invalid_dir or not has_sandbox:
            diverted[ident] = known
            skipped.append(number)
            if invalid_dir:
                invalid_dirs.append(number)
            continue
        rows.append({**known, 'sandbox': sandbox})
    if diverted:
        if type(running) is not list:
            raise ValueError('invalid chief running entries')
        for row in running:
            if type(row) is not dict or type(row.get('unit')) is not str:
                raise ValueError('invalid chief running entry')
            skipped_peer = diverted.get(row['unit'])
            if skipped_peer is not None and (row.get('dir') != skipped_peer['dir']
                                             or type(row.get('seat')) is not int
                                             or row['seat'] != skipped_peer['seat']):
                raise ValueError('unbound chief launch/running identity')
            if skipped_peer is not None:
                # Diverting a launch does not classify its running state as historical.
                _stream(home, row['dir'])
    return rows, skipped, invalid_dirs


def _collect_report_line(raw):
    """Only an existing cleanly decoded, non-operative first line is skippable."""
    if not raw:
        raise ValueError('empty chief report')
    first = raw.split(b'\n', 1)[0].removesuffix(b'\r').decode('utf-8')
    match = OPERATIVE.fullmatch(first)
    return None if match is None else match[1]


def _read_home(home, key):
    path = Path(home)
    if not _matches_source_pin(path) or not path.is_dir():
        raise ValueError('unavailable chief home')
    state, state_mark = _read(path / ('state-' + key + '.json'))
    launches, launches_mark = _read(path / 'launches.jsonl')
    state_doc = json.loads(state)
    running = state_doc.get('running') if type(state_doc) is dict else None
    rows, skipped_launches, invalid_dirs = _collect_launch_rows(launches.encode('utf-8'), home, key, running, None)
    skipped_reports = []
    result = {'state': state_doc, 'state_mark': state_mark,
              'launches': rows, 'launches_mark': launches_mark, 'reports': []}
    for item in sorted(path.iterdir()):
        if not SLUG.fullmatch(item.name):
            continue
        if item.is_symlink() or not item.is_dir():
            continue
        for report in sorted(item.iterdir()):
            if not REPORT.fullmatch(report.name):
                continue
            raw, mark = _read(report)
            status = _collect_report_line(raw.encode('utf-8'))
            if status is None:
                skipped_reports.append(str(report))
            else:
                result['reports'].append({'path': str(report), 'mark': mark, 'status': status})
    result['reports'].sort(key=lambda report: report['path'])
    if skipped_reports or skipped_launches:
        result['skipped'] = {'reports': sorted(skipped_reports), 'launches': skipped_launches}
        if invalid_dirs:
            result['skipped']['launches_invalid_dir'] = invalid_dirs
    return result


def _line(machine, path, epoch_ms):
    if machine not in RING_LOG or type(epoch_ms) is not int or epoch_ms < 0:
        raise ValueError('invalid ring identity')
    wall = datetime.datetime.fromtimestamp(epoch_ms//1000, datetime.timezone.utc).strftime('%H:%M:%S')
    return f'{epoch_ms//1000}.{epoch_ms%1000:03d} {wall} RING {machine} file {path}\n'


def _append_once(path, line):
    # One conveyor writer under drive.lock. Reading for exact identity handles an
    # ack lost after append; this is not a protocol change to the live watcher.
    checked = Path(path)
    if not _matches_source_pin(checked) or not checked.is_file():
        raise ValueError('unavailable watcher log')
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'a+', buffering=1, encoding='utf-8') as f:
        opened = os.fstat(f.fileno())
        if not stat.S_ISREG(opened.st_mode):
            raise ValueError('watcher log is not a regular file')
        f.seek(0)
        if not any(row == line for row in f):
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
        named = checked.lstat()
        if (opened.st_dev, opened.st_ino) != (named.st_dev, named.st_ino):
            raise ValueError('watcher log rotated during append')


def lane_operation(c):
    if c.get("bounded") is True:
        return bounded_lane_operation(c)
    """The caller sends only a named op, pinned machine/chief, and validated identity."""
    machine, chief = c.get('machine'), c.get('chief')
    if (machine, chief) not in HOMES:
        raise ValueError('unknown chief home')
    home, key = HOMES[machine, chief]
    op = c.get('op')
    try:
        if op == 'chief-stream-read' and set(c) == {'op','machine','chief'}:
            return {'snapshot': _read_home(home, key)}
        if op == 'chief-stream-ring' and set(c) == {'op','machine','chief','stream','path','epoch_ms'}:
            path = _report_path(home, c['stream'], c['path'])
            _append_once(RING_LOG[machine], _line(machine, path, c['epoch_ms']))
            return {'appended': True}
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        return {'unavailable': True}
    raise ValueError('invalid chief ingest operation')


def _rows(raw, home, key):
    def mark(value):
        return (type(value) is list and len(value) == 3 and
                all(type(x) is int and x >= 0 for x in value[:2]) and
                isinstance(value[2], str) and bool(re.fullmatch('[0-9a-f]{64}', value[2])))
    def unit(x):
        if (type(x['seat']) is not int or x['seat'] < 1 or type(x['unit']) is not str or
                not re.fullmatch(r'chief-' + key + r'-s' + str(x['seat']) + r'-\d{8}-\d{6}', x['unit'])):
            raise ValueError('invalid chief unit')
        return x['unit']
    state = raw['state']
    if not all(mark(raw[k]) for k in ('state_mark', 'launches_mark')):
        raise ValueError('invalid source watermark')
    posture = {k: state[k] for k in ('last_reading','attributed')}
    if any(not _finite(v) or v < 0 for v in posture.values()):
        raise ValueError('invalid chief posture')
    if any(type(rows) is not list for rows in (state['running'],raw['launches'],raw['reports'])):
        raise ValueError('invalid chief rows')
    running, launches, reports = {}, {}, {}
    for x in state['running']:
        ident = unit(x)
        if ident in running or not _finite(x['reading_at_launch']):
            raise ValueError('invalid running entry')
        running[ident] = {'stream': _stream(home, x['dir']), 'unit': ident, 'seat': x['seat'],
                          'reading_at_launch': x['reading_at_launch']}
    for x in raw['launches']:
        ident = unit(x)
        if x['chief'] != key or not _finite(x['ts']) or not _finite(x['pool_at_launch']):
            raise ValueError('invalid chief launch row')
        sandbox, model = x['sandbox'], x['model']
        if (sandbox not in ('default','read-only','workspace-write','danger-full-access')
                or type(model) is not str or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', model)):
            raise ValueError('invalid chief launch model or sandbox')
        row = dict(stream=_stream(home, x['dir']), unit=ident, seat=x['seat'], ts=x['ts'],
                   pool_at_launch=x['pool_at_launch'], sandbox=sandbox, model=model)
        if ident in launches and launches[ident] != row:
            raise ValueError('conflicting chief launch identity')
        launches[ident] = row
    for ident in running.keys() & launches.keys():
        if any(running[ident][k] != launches[ident][k] for k in ('stream','seat')):
            raise ValueError('unbound chief launch/running identity')
    for x in raw['reports']:
        p = Path(x['path'])
        stream = _stream(home, str(p.parent))
        _report_path(home, stream, x['path'])
        if str(p) in reports or not mark(x['mark']) or x['status'] not in ('COMPLETE','PARTIAL','BLOCKED'):
            raise ValueError('invalid chief report')
        reports[str(p)] = dict(stream=stream, mark=x['mark'], status=x['status'])
    return dict(running=running, launches=launches, reports=reports, posture=posture,
                state_mark=raw['state_mark'], launches_mark=raw['launches_mark'])


def _id(chief, stream):
    pid = f'chief-stream-{chief}-{stream}'
    if len(pid) > 80:
        raise ValueError('chief stream id too long')
    return pid


def validate_record(p):
    machine, chief = p['machine'], p['chief']
    home, _ = HOMES[machine, chief]
    stream = _stream(home, p['work_dir'])
    if (p['driver'] != DRIVER or p['package_id'] != _id(chief, stream) or
            p['family'] != 'codex' or p['state'] not in STATES or
            any(key in p for key in ('work_orders','work_order_pin','deliverable_manifest',
                                    'deliverable_manifest_sha256','seat_pool'))):
        raise ValueError('invalid observe-only chief stream')
    if 'chief_report' in p:
        _report_path(home, stream, p['chief_report'])


def _ring_epoch(p, path, clock):
    stamp = int(clock() * 1000)
    for ev in p.get('events', []):
        ring = ev.get('evidence', {}).get('chief_ring', {})
        if ring.get('path') == path:
            stamp = max(stamp, ring['epoch_ms'] + 1)
    _line(p['machine'], path, stamp)
    return stamp


def _emit(p, event, state, name, source, **evidence):
    events = p.get('events', [])
    if any(item.get('evidence', {}).get('chief_source') == source for item in events):
        return
    home, _ = HOMES[p['machine'], p['chief']]
    event(p, state, name, chief_source=source, chief=p['chief'], home=home,
          stream_dir=p['work_dir'], **evidence)


def _ring_request(p, path, clock):
    home, _ = HOMES[p['machine'], p['chief']]
    return {'op':'chief-stream-ring', 'machine':p['machine'], 'chief':p['chief'],
            'stream':_stream(home, p['work_dir']), 'path':path,
            'epoch_ms':_ring_epoch(p, path, clock)}


def close_event(p, event, remote, state, operator_name, **evidence):
    """Called only by the existing operator settle path under drive.lock."""
    # ops has prepared settled fields but has not written the new state yet.
    validate_record(p)
    if state not in SETTLED or p['state'] in SETTLED or 'chief_report' not in p:
        raise ValueError('chief stream settlement requires a tracked chief report')
    ring = _ring_request(p, p['chief_report'], time.time)
    if p.get('chief_observation_policy'):
        # Capture original log identity before any append-capable call. If it
        # cannot be qualified, settlement remains valid and the ring is held.
        identity = None
        try:
            answer = remote({**ring, 'bounded': True, 'phase': 'identify'})
            seen = answer.get('identity')
            if _ring_identity(seen):
                identity = seen
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError):
            pass
        event(p, state, operator_name, **evidence, chief_ring=ring, chief_ring_log=identity,
              chief=p['chief'], stream_dir=p['work_dir'], chief_report=p['chief_report'])
        if identity is not None:
            try:
                _controller_admit_close(p, p['events'][-1])
                remote({**ring, 'bounded': True, 'phase': 'append', 'identity': identity})
            except Exception:
                pass
        return
    event(p, state, operator_name, **evidence, chief_ring=ring,
          chief=p['chief'], stream_dir=p['work_dir'], chief_report=p['chief_report'])
    # The source record already contains the durable outbox. A failed append
    # cannot roll back operator settlement, and cycle retries the exact same id.
    try:
        remote(ring)
    except Exception:
        pass


def _verified_ring(p, ring):
    # Runtime evidence has no work-order pin; it may not select any other op.
    validate_record(p)
    home, _ = HOMES[p['machine'], p['chief']]
    stream = _stream(home, p['work_dir'])
    path = _report_path(home, stream, ring['path'])
    stamp = ring['epoch_ms']
    _line(p['machine'], path, stamp)
    expected = {'op':'chief-stream-ring', 'machine':p['machine'], 'chief':p['chief'],
                'stream':stream, 'path':path, 'epoch_ms':stamp}
    if ring != expected:
        raise ValueError('unbound persisted ring')
    return expected


def _apply(machine, chief, old, new, indexed, event, now):
    home, _ = HOMES[machine, chief]
    historical = old is None
    old = old or {'running':{},'launches':{},'reports':{},'posture':{}}
    if any(new['launches'].get(unit) != row for unit, row in old['launches'].items()):
        raise ValueError('chief launch history changed')
    known = {row['stream'] for k in ('running','launches','reports') for row in new[k].values()}
    known.update(row['stream'] for row in old['running'].values())
    # Fail before touching anything in this home on collision or equivocation.
    for stream in known:
        pid = _id(chief, stream)
        p = indexed.get(pid)
        if p and (p.get('driver'),p.get('machine'),p.get('chief'),p.get('work_dir')) != (
                DRIVER,machine,chief,str(Path(home)/stream)):
            raise ValueError('chief stream id collision')
        candidates = [r for r in new['reports'].values() if r['stream'] == stream]
        if candidates:
            latest_mtime = max(r['mark'][0] for r in candidates)
            newest = {r['status'] for r in candidates if r['mark'][0] == latest_mtime}
            if len(newest) != 1:
                raise ValueError('ambiguous newest chief report')
    for stream in sorted(known):
        pid = _id(chief, stream)
        p = indexed.get(pid)
        if p is None:
            p = dict(package_id=pid, driver=DRIVER, family='codex', machine=machine,
                     chief=chief, work_dir=str(Path(home)/stream))
            indexed[pid] = p
        active = {u:r for u,r in new['running'].items() if r['stream'] == stream}
        before = {u:r for u,r in old['running'].items() if r['stream'] == stream}
        arrivals = [new['launches'][u] for u in sorted(new['launches'].keys() - old['launches'].keys())
                    if new['launches'][u]['stream'] == stream]
        projection = [arrivals, active, before,
                      new['posture'], new['state_mark'], new['launches_mark']]
        if (p.get('state') is None or arrivals or active != before or
                (active and old['posture'] != new['posture'])):
            name = ('chief-stream-running' if active
                    else 'chief-stream-running-ended' if before
                    else 'chief-stream-launch-observed')
            if name == 'chief-stream-launch-observed' and not arrivals:
                name = 'chief-stream-discovered'
            _emit(p, event, p.get('state', 'building'), name, _digest(['activity',stream,projection]),
                  pool_posture=new['posture'], launches=arrivals, running=list(active.values()),
                  ended=sorted(before.keys() - active.keys()))
        candidates = sorted(((r['mark'][0], path, r) for path,r in new['reports'].items()
                             if r['stream'] == stream), key=lambda row: row[:2])
        # Each changed source produces an observation. Older reports remain
        # evidence only and cannot override the newest operative report.
        for _, path, report in candidates:
            if old['reports'].get(path) == report:
                continue
            current = path == candidates[-1][1] and p['state'] not in SETTLED
            status = report['status']
            state = ('blocked' if status == 'BLOCKED' else 'built') if current else p['state']
            token = _digest(['report',path,report])
            if any(ev.get('evidence', {}).get('chief_source') == token for ev in p.get('events', [])):
                continue
            evidence = dict(chief_report=path, report_status=status, report_mark=report['mark'],
                            pool_posture=new['posture'], operative=current)
            if current:
                p['chief_report'] = path
                p['awaiting_five'] = True
                if not historical:
                    evidence['chief_ring'] = _ring_request(p, path, now)
            name = ('chief-stream-blocked' if state == 'blocked' else 'chief-stream-finished'
                    ) if current else 'chief-stream-report-observed'
            _emit(p, event, state, name, token, **evidence)


def ingest(root, packages, errors, event, remote, atomic, now=time.time):
    """One pass under the cycle lock; failures are per-home and do not affect driving."""
    watermark = root / 'chief-ingest.json'
    if watermark.exists():
        try:
            saved = json.loads(watermark.read_text(encoding='utf-8'))
            homes, acked = saved['homes'], saved['ring_ack']
            if type(homes) is not dict or type(acked) is not dict:
                raise ValueError('invalid ingest watermark')
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            errors['chief-ingest'] = 'chief ingest watermark unavailable'
            return
    else:
        homes, acked = {}, {}
    indexed = {p['package_id']:p for p in packages}
    for machine, chief in HOMES:
        home, key = HOMES[machine, chief]
        label = machine + '/' + chief
        try:
            res = remote({'op':'chief-stream-read','machine':machine,'chief':chief})
            snapshot = _rows(res['snapshot'], home, key)
            _apply(machine, chief, homes.get(label), snapshot, indexed, event, now)
            homes[label] = snapshot
        except Exception:
            errors['chief-' + label] = 'chief home unavailable or unverifiable'
    for p in indexed.values():
        if p.get('driver') != DRIVER or 'events' not in p:
            continue
        for ev in p['events']:
            ring = ev.get('evidence', {}).get('chief_ring')
            if ring is None or ev['event_id'] in acked:
                continue
            try:
                if remote(_verified_ring(p, ring)).get('appended') is not True:
                    raise ValueError('ring append not acknowledged')
                acked[ev['event_id']] = True
            except Exception:
                errors['ring-' + ev['event_id']] = 'chief ring append unavailable; retry same identity'
    packages[:] = [p for p in indexed.values() if p.get('driver') != DRIVER or 'events' in p]
    try:
        atomic(watermark, {'homes':homes, 'ring_ack':acked})
    except OSError:
        errors['chief-ingest'] = 'chief ingest watermark could not be persisted'

# Enabled profiles use these bounds; the legacy direct helpers remain intact.
_SOURCE_SECONDS = 2
_SOURCE_ENTRIES = 2048
_SOURCE_BYTES = 8 * 1024 * 1024
_RING_BYTES = 8 * 1024 * 1024
_RING_ROWS = 100000


class _SourceBudget:
    def __init__(self):
        self.end = time.monotonic() + _SOURCE_SECONDS
        self.entries = _SOURCE_ENTRIES
        self.remaining = _SOURCE_BYTES

    def step(self):
        self.entries -= 1
        if self.entries < 0 or time.monotonic() >= self.end:
            raise ValueError('chief source budget exceeded')

    def take(self, size):
        self.step()
        self.remaining -= size
        if size < 0 or self.remaining < 0:
            raise ValueError('chief source byte budget exceeded')


def _fingerprint(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _object_no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate observation field')
        out[key] = value
    return out


def _bounded_json(data):
    def refuse(_):
        raise ValueError('nonfinite observation value')
    return json.loads(data, object_pairs_hook=_object_no_duplicates, parse_constant=refuse)


def _bounded_source_at(parent, name, budget):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    with os.fdopen(os.open(name, flags, dir_fd=parent), 'rb') as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError('chief source not regular')
        budget.take(before.st_size)
        raw = stream.read(before.st_size + 1)
        after = os.fstat(stream.fileno())
    named = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if (len(raw) != before.st_size or _fingerprint(before) != _fingerprint(after)
            or _fingerprint(before) != _fingerprint(named)):
        raise ValueError('chief source changed')
    budget.step()
    return raw, [before.st_mtime_ns, before.st_size, hashlib.sha256(raw).hexdigest()], _fingerprint(before)


def _bounded_read_home(home, key):
    budget = _SourceBudget()
    path = Path(home)
    if not _matches_source_pin(path):
        raise ValueError('chief home is not pinned')
    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    root = os.open(path, dir_flags)
    observations = []
    try:
        root_mark = _fingerprint(os.fstat(root))
        state_name, launches_name = 'state-' + key + '.json', 'launches.jsonl'
        state_bytes, state_mark, state_identity = _bounded_source_at(root, state_name, budget)
        launch_bytes, launches_mark, launch_identity = _bounded_source_at(root, launches_name, budget)
        state = _bounded_json(state_bytes)
        if type(state['running']) is not list:
            raise ValueError('invalid chief running entries')
        lean_running = []
        for row in state['running']:
            budget.step()
            lean_running.append({name: row[name] for name in ('seat','unit','dir','reading_at_launch')})
        launches, skipped_launches, invalid_dirs = _collect_launch_rows(launch_bytes, home, key, lean_running, budget.step)
        reports, skipped_reports = [], []
        with os.scandir(root) as listing:
            for entry in listing:
                budget.step()
                if not SLUG.fullmatch(entry.name) or not entry.is_dir(follow_symlinks=False):
                    continue
                stream = os.open(entry.name, dir_flags, dir_fd=root)
                try:
                    stream_mark = _fingerprint(os.fstat(stream))
                    observed = []
                    with os.scandir(stream) as children:
                        for child in children:
                            budget.step()
                            if not REPORT.fullmatch(child.name):
                                continue
                            raw, mark, identity = _bounded_source_at(stream, child.name, budget)
                            status = _collect_report_line(raw)
                            report_path = str(path / entry.name / child.name)
                            if status is None:
                                skipped_reports.append(report_path)
                            else:
                                reports.append({'path': report_path, 'mark': mark, 'status': status})
                            # Even skipped files must survive the same identity recheck.
                            observed.append((child.name, identity))
                    observations.append((entry.name, stream_mark, observed))
                finally:
                    os.close(stream)
        for stream_name, stream_mark, observed in observations:
            budget.step()
            stream = os.open(stream_name, dir_flags, dir_fd=root)
            try:
                if _fingerprint(os.fstat(stream)) != stream_mark:
                    raise ValueError('chief stream changed')
                for file_name, stamp in observed:
                    budget.step()
                    if _fingerprint(os.stat(file_name, dir_fd=stream, follow_symlinks=False)) != stamp:
                        raise ValueError('chief report changed')
            finally:
                os.close(stream)
        for name, stamp in ((state_name,state_identity),(launches_name,launch_identity)):
            if _fingerprint(os.stat(name, dir_fd=root, follow_symlinks=False)) != stamp:
                raise ValueError('chief source changed')
        if (_fingerprint(os.fstat(root)) != root_mark or
                _fingerprint(path.lstat()) != root_mark):
            raise ValueError('chief home changed')
        result = {'state': {'attributed':state['attributed'], 'last_reading':state['last_reading'],
                            'running':lean_running},
                  'state_mark':state_mark, 'launches':launches, 'launches_mark':launches_mark,
                  'reports':sorted(reports, key=lambda report: report['path'])}
        _rows(result, home, key)
        if skipped_reports or skipped_launches:
            result['skipped'] = {'reports': sorted(skipped_reports), 'launches': skipped_launches}
            if invalid_dirs:
                result['skipped']['launches_invalid_dir'] = invalid_dirs
        if len(json.dumps(result, ensure_ascii=True, allow_nan=False).encode('ascii')) > _SOURCE_BYTES:
            raise ValueError('chief snapshot output too large')
        budget.step()
        return result
    finally:
        os.close(root)


def _ring_identity(value):
    return (type(value) is list and len(value) == 4
            and all(type(x) is int and 0 <= x < 2**128 for x in value[:3])
            and value[1] > 0 and value[2] <= _RING_BYTES
            and type(value[3]) is str and re.fullmatch('[0-9a-f]{64}', value[3]))


def _bounded_ring(path, line, phase, identity=None):
    """Never append on a different log generation or unproven original prefix."""
    checked = Path(path)
    if not _matches_source_pin(checked):
        raise ValueError('watcher log is not pinned')
    deadline = time.monotonic() + _SOURCE_SECONDS
    mode = os.O_RDONLY if phase == 'identify' else os.O_RDWR | os.O_APPEND
    flags = mode | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    payload = line.encode('utf-8')
    with os.fdopen(os.open(checked, flags), 'rb', buffering=0) as stream:
        opened = os.fstat(stream.fileno())
        pair = [opened.st_dev, opened.st_ino]
        if not stat.S_ISREG(opened.st_mode) or opened.st_size > _RING_BYTES:
            raise ValueError('watcher log is not a bounded regular file')
        if phase == 'append' and (not _ring_identity(identity) or identity[:2] != pair
                                    or opened.st_size < identity[2]):
            raise ValueError('watcher log generation changed')
        # Read exactly the bounded prefix: a concurrent append is not a reason
        # to scan beyond the original verified size or duplicate a known line.
        raw = stream.read(opened.st_size)
        if (len(raw) != opened.st_size or raw.count(b'\n') > _RING_ROWS
                or (raw and not raw.endswith(b'\n'))
                or _fingerprint(os.fstat(stream.fileno())) != _fingerprint(opened)
                or _fingerprint(checked.lstat()) != _fingerprint(opened)
                or time.monotonic() >= deadline):
            raise ValueError('watcher log changed during scan')
        if phase == 'identify':
            return pair + [len(raw), hashlib.sha256(raw).hexdigest()]
        if hashlib.sha256(raw[:identity[2]]).hexdigest() != identity[3]:
            raise ValueError('watcher log original prefix changed')
        if payload not in raw.splitlines(keepends=True):
            if len(raw) + len(payload) > _RING_BYTES or raw.count(b'\n') >= _RING_ROWS:
                raise ValueError('watcher log append exceeds bounds')
            if os.write(stream.fileno(), payload) != len(payload):
                raise OSError('short watcher append')
            os.fsync(stream.fileno())
        named = checked.lstat()
        after = os.fstat(stream.fileno())
        if ([named.st_dev, named.st_ino] != pair or [after.st_dev, after.st_ino] != pair
                or after.st_size > _RING_BYTES or after.st_size < opened.st_size
                or time.monotonic() >= deadline):
            raise ValueError('watcher log changed during append')
        return True


def bounded_lane_operation(c):
    machine, chief = c.get('machine'), c.get('chief')
    if type(machine) is not str or type(chief) is not str or (machine, chief) not in HOMES:
        return {'unavailable': True}
    home, key = HOMES[machine, chief]
    try:
        if c.get('bounded') is not True:
            return {'unavailable': True}
        if c.get('op') == 'chief-stream-read' and set(c) == {'op','machine','chief','bounded'}:
            return {'snapshot': _bounded_read_home(home, key)}
        if c.get('op') == 'chief-stream-read' and set(c) == {'op','machine','chief','bounded','page'}:
            page = c['page']
            if (type(page) is not int or not 0 <= page < 16):
                raise ValueError('invalid source continuation')
            snapshot = _bounded_read_home(home, key)
            raw = json.dumps(snapshot, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
            width = 65536
            start = page * width
            if len(raw) > width * 16 or start >= len(raw):
                raise ValueError('source continuation exceeds hard bound')
            return {'page': page, 'total': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                    'data': base64.b64encode(raw[start:start + width]).decode('ascii')}
        if c.get('op') == 'chief-stream-ring':
            expected = {'op','machine','chief','stream','path','epoch_ms','bounded','phase'}
            phase = c.get('phase')
            if ((phase == 'identify' and set(c) == expected) or
                    (phase == 'append' and set(c) == expected | {'identity'})):
                path = _report_path(home, c['stream'], c['path'])
                line = _line(machine, path, c['epoch_ms'])
                result = _bounded_ring(RING_LOG[machine], line, phase, c.get('identity'))
                return {'identity':result} if phase == 'identify' else {'appended':result}
    except (OSError, ValueError, KeyError, IndexError, AttributeError, TypeError, OverflowError, RecursionError):
        pass
    return {'unavailable': True}
