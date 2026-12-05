"""Durable grade-only continuation for the lane watcher."""
import base64
from collections import ChainMap
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile

import grade_host as host
from grade_host import unique_fields


SCOPE_CHECKS = {'scope-clean', 'canary-clean'}
ENFORCING = {'snapshot-clean', 'template-flow'} | SCOPE_CHECKS
PACKAGE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}')
MODEL = re.compile(r'gpt-6\.\d+-(sol|astra)')
EFFORTS = {'low', 'medium', 'high', 'xhigh', 'max', 'ultra'}
TRIGGERS_ADMISSION_VERSION = 1
CONVEYOR_HELPER = '/srv/archive/windmill-stack/pilot/conveyor/source/conveyor/triggers_dispatch.py'
CONVEYOR_MACHINE = {'handheld-ts': 'handheld', 'pclinux-ts': 'pc'}
TERMINAL = {'launched', 'finished', 'uncertain', 'skipped'}
HOLD_POLICY_VERSION = 1


def validate_pregrade_scope(block):
    fields = {'allowed_paths', 'protected_paths', 'forbidden_tokens'}
    if not isinstance(block, dict) or block.keys() != fields:
        raise ValueError
    if any(not isinstance(block[field], list) for field in fields):
        raise ValueError
    for value in block['allowed_paths'] + block['protected_paths']:
        path = host.relative(value)
        if path.as_posix() != value.removesuffix('/') or any(ord(char) < 32 for char in value):
            raise ValueError
    if any(not isinstance(token, str) or not token for token in block['forbidden_tokens']):
        raise ValueError


def parse_spec(raw, builder, staging_root):
    try:
        spec = json.loads(raw, object_pairs_hook=unique_fields)
        package = spec['package']
        if not PACKAGE.fullmatch(package) or type(spec['builder_seat']) is not int or spec['builder_seat'] != builder:
            raise ValueError
        model, effort = spec['grade_model'], spec['grade_effort']
        if not MODEL.fullmatch(model) or effort not in EFFORTS:
            raise ValueError
        landing = spec['landing_instruction']
        if not isinstance(landing, str) or not landing.strip():
            raise ValueError
        staging = Path(host.canonical(spec['grade_staging_dir']))
        brief = Path(host.canonical(spec['grade_brief_path']))
        if staging.parent != Path(host.canonical(staging_root)) or not PACKAGE.fullmatch(staging.name):
            raise ValueError
        brief_relative = host.relative(brief.relative_to(staging).as_posix())
        excluded = spec.get('grade_excluded_seats', [])
        if not isinstance(excluded, list) or any(type(seat) is not int or not 1 <= seat <= 7 for seat in excluded):
            raise ValueError
        run_id = spec.get('observation_run_id')
        if run_id is not None and (not isinstance(run_id, str) or not PACKAGE.fullmatch(run_id)):
            raise ValueError
        route = spec.get('route', 'seat')
        if route not in ('seat', 'conveyor', 'six', 'seven'):
            raise ValueError
        if 'pregrade_scope' in spec:
            validate_pregrade_scope(spec['pregrade_scope'])
        if 'pregrade_suite' in spec:
            host.suite_pairs(spec['pregrade_suite'])
    except (AttributeError, KeyError, TypeError, ValueError):
        raise host.Hold('malformed-follow-on') from None
    sandbox = host.grade_sandbox(spec)
    return dict(package=package, staging=str(staging), brief=str(brief_relative), model=model,
                effort=effort, sandbox=sandbox, landing=landing, excluded=sorted({builder, *excluded}),
                inputs=spec.get('grade_inputs'), brief_source=spec.get('grade_brief_source', 'grade-brief.md'),
                run_id=run_id, route=route,
                **{key: spec[key] for key in ('pregrade_scope', 'pregrade_suite') if key in spec})


def probe_observer_capability():
    return host.probe_observer_capability(shutil.which('bwrap'))


def observe_snapshot(directory, config, package, run_id, pin, archive):
    mode = config.get('observer_net_mode', 'unshared')
    if mode == 'unavailable':
        raise host.Hold('observer-unavailable')
    base = Path(config['observer_base']).expanduser().resolve(strict=True)
    for name in ('checklist/observe.py', 'checklist/rules.json'):
        expected = config['observer_pins'][name]
        if host.sha((base / name).read_bytes()) != expected:
            raise host.Hold('observer-pin-mismatch')
    # Keep input copies separate from the trusted runner and from report output.
    with tempfile.TemporaryDirectory(prefix='snapshot-', dir=directory) as folder:
        tree = Path(folder)
        with tarfile.open(fileobj=io.BytesIO(base64.b64decode(archive, validate=True)), mode='r:gz') as bundle:
            for member in bundle:
                name = host.relative(member.name)
                if not member.isfile():
                    raise host.Hold('unsafe-observer-snapshot')
                dest = tree / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open('xb') as out, bundle.extractfile(member) as source:
                    while data := source.read(65536):
                        out.write(data)
                os.utime(dest, (member.mtime, member.mtime))
        host.verify(tree, pin)
        # The checklist inventories the verified snapshot in file-list mode.
        network_args = [] if mode == 'fallback' else ['--unshare-net']
        result = subprocess.run(
            ['bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
             '--die-with-parent', *network_args, '--chdir', str(tree),
             'python3', '-B', str(base / 'checklist/observe.py'), str(tree), '--run-id', run_id],
            capture_output=True, check=True, text=True, timeout=30)
        host.verify(tree, pin)
    report = json.loads(result.stdout)
    if mode == 'fallback' and isinstance(report, dict):
        report['net_isolation'] = 'unavailable-fallback'
    return report


def report_checks(report, key):
    entries = report.get(key, [])
    if not isinstance(entries, list) or any(not isinstance(entry, dict) or
                                            not isinstance(entry.get('check'), str) for entry in entries):
        raise host.Hold('invalid-observer-report')
    return {entry['check'] for entry in entries}


def replace_board(path, original, updated, mode, *, prefix):
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=prefix) as folder:
        temporary = Path(folder) / path.name
        with temporary.open('w') as out:
            out.write(updated)
            os.fchmod(out.fileno(), mode)
            out.flush()
            os.fsync(out.fileno())
        # Preserve a concurrent edit for the next poll.
        if path.read_text() != original:
            raise host.Hold('now-edited-concurrently')
        os.replace(temporary, path)


def note_now(config, package, launch):
    """Return whether the launch note is present in the package section."""
    path = Path(config['now_path']).expanduser().resolve()
    try:
        with path.open() as original:
            text = original.read()
            mode = stat.S_IMODE(os.fstat(original.fileno()).st_mode)
    except FileNotFoundError:
        return False
    # Bold headings can include a status suffix before the closing markup.
    section = re.search(r'^#{1,6}[ \t]+(?:(?P<bold>\*\*)|(?P<markup>`|))' + re.escape(package) +
                        r'(?(bold)(?:(?: — |: )(?:(?!\*\*)[^\n])+)?\*\*|(?P=markup))'
                        r'(?=$|[\s*:—(])[^\n]*', text, flags=re.M)
    if section is None:
        return False
    end = re.search(r'^#{1,6}\s+', text[section.end():], flags=re.M)
    bottom = section.end() + end.start() if end else len(text)
    unit = launch['unit']
    if unit in text[section.end():bottom]:
        return True
    pool = launch.get('pool')
    used = pool.get('used_percent') if isinstance(pool, dict) else None
    legacy_reading = f', pool {used:g}%' if type(used) in (int, float) and 0 <= used <= 100 else ''
    line = (f"- Independent grade launched on {launch['host']} seat {launch['seat']} "
            f"(job `{launch['job']}`, unit `{unit}`{legacy_reading}).")
    patched = text[:section.end()] + '\n\n' + line + text[section.end():]
    replace_board(path, text, patched, mode, prefix='.NOW-grade-')
    return True


class GradeDispatcher:
    def __init__(self, watcher, remote=None, observer=observe_snapshot, board=note_now,
                 capability_probe=probe_observer_capability):
        from lane_watcher import ssh

        self.watcher = watcher
        capability = dict(capability_probe(), probed_at=watcher.clock())
        self.config = ChainMap({'observer_net_mode': capability['mode']}, watcher.config['grade_dispatch'])
        self.sources = {spec['id']: spec for spec in watcher.config['sources']
                        if spec.get('grade_builder_seat')}
        self.grade_hosts = {source['host']: source for source in self.sources.values() if source.get('host')}
        self.conveyor_source = next((spec for spec in watcher.config['sources']
                                     if spec.get('kind') == 'conveyor' and spec.get('host')), None)
        self.remote = remote or ssh
        self.fix_router = None
        self.observer, self.board = observer, board
        self.helper = Path(host.__file__).read_text()
        watcher.state['grade_dispatch_capability'] = capability
        watcher.state['grade_dispatch_admission_versions'] = [
            TRIGGERS_ADMISSION_VERSION, host.TRIGGERS_ADMISSION_VERSION,
        ]
        watcher.save()
        watcher.log('grade-dispatch-capability', **capability)

    @property
    def jobs(self):
        return self.watcher.state.setdefault('grade_dispatch', {})

    def supports(self, event):
        return event['kind'] == 'build-finish' and event['source'] in self.sources

    def collect(self, key, event):
        source = self.sources[event['source']]
        identity = host.sha(json.dumps([source.get('host'), event['path']]).encode())
        row = self.jobs.setdefault(identity, {'event': event, 'phase': 'new', 'attempts': [],
                                               'identity': identity})
        if row.get('wake_ordinary'):
            self.watcher.state['pending'][key] = dict(event, kind=row['wake_ordinary'])
        elif row['phase'] == 'held' and row.get('reason') == 'build-status-not-successful':
            row['event'] = event

    def rpc(self, row, operation, *, target_host=None, **args):
        source = self.sources[row['event']['source']]
        if operation != 'discover_many':
            target_host = target_host or row.get('grade_host')
            if target_host and target_host != source.get('host'):
                if target_host not in self.grade_hosts:
                    raise ValueError('grading host is no longer configured')
                source = self.grade_hosts[target_host]
        args.update(home=self.config['home'], staging_root=self.config['staging_root'])
        if operation in ('launch', 'pregrade_suite'):
            args['helper'] = self.helper
        program = self.helper + '\nprint(json.dumps(respond(' + repr(operation) + ', json.loads(' + repr(json.dumps(args)) + '))))\n'
        result = json.loads(self.remote(source, program))
        if 'error' in result:
            raise host.Hold(result['error'])
        return result

    def dispatch_admission(self, machine, work_dir, *, record=None, build_job=None, **target):
        request = dict(scope='host' if target else 'watcher', route='watcher',
                       version=TRIGGERS_ADMISSION_VERSION, machine=machine, work_dir=work_dir, **target)
        if record is not None:
            request.update(package=record['package_id'], attempt=build_job.name,
                           job_dir=host.canonical(build_job))
        if self.conveyor_source is None or machine is None:
            raise host.Hold('conveyor-admission-ownership-unavailable')
        program = ('import subprocess, sys\n'
                   'result = subprocess.run([sys.executable, ' + repr(CONVEYOR_HELPER) + ', "admission"],'
                   ' input=' + repr(json.dumps(request)) + ', text=True, capture_output=True,'
                   ' timeout=10, check=True)\nprint(result.stdout)\n')
        try:
            response = json.loads(self.remote(self.conveyor_source, program))
        except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
            raise host.Hold('conveyor-admission-ownership-unavailable') from error
        if (not isinstance(response, dict) or type(response.get('allow')) is not bool
                or type(response.get('mapped')) is not bool or type(response.get('enrolled')) is not bool
                or type(response.get('version')) is not int or response['version'] < TRIGGERS_ADMISSION_VERSION):
            raise host.Hold('conveyor-admission-ownership-unavailable')
        if not response['allow']:
            reason = response.get('reason')
            if not isinstance(reason, str) or not re.fullmatch('[a-z0-9-]{1,70}', reason):
                reason = 'ownership-unavailable'
            raise host.Hold('conveyor-admission-' + reason)
        if response['mapped'] != (record is not None) or response['enrolled'] and not response['mapped']:
            raise host.Hold('conveyor-admission-identity-mismatch')
        if response['enrolled'] and response.get('returning') is not True:
            raise host.Hold('conveyor-admission-not-returning-owner')
        return response

    def resolve_grade_host(self, row, spec, builder_host):
        args = {key: spec[key] for key in ('staging', 'brief')}
        if spec.get('inputs') is not None:
            args['inputs'] = spec['inputs']

        def check(target, verify_pin=False):
            result = self.rpc(row, 'staging_probe', target_host=target, verify_pin=verify_pin, **args)
            if not isinstance(result, dict) or type(result.get('present')) is not bool:
                raise ValueError('invalid staging probe response')
            if 'pin' in result and (not result['present'] or not re.fullmatch(r'[a-f0-9]{64}', result['pin'])):
                raise ValueError('invalid staging probe pin')
            return result

        builder_stage = check(builder_host)
        match = (builder_host, builder_stage.get('pin')) if builder_stage['present'] else None
        for target in self.grade_hosts:
            if target == builder_host:
                continue
            result = check(target, verify_pin=True)
            if result['present']:
                if match is not None:
                    raise host.Hold('grade-staging-already-populated')
                match = target, result.get('pin')
        return match or (builder_host, None)

    def wake(self, row, reason):
        from lane_watcher import digest

        event = row['event']
        signal = {'kind': 'grade-dispatch-hold', 'source': event['source'],
                  'path': event['path'], 'version': event['version'], 'reason': reason}
        if row.get('hash'):
            signal['spec_hash'] = row['hash']
        identity = digest(signal)
        if identity not in self.watcher.state['seen']:
            self.watcher.state['seen'][identity] = self.watcher.clock()
            self.watcher.state['pending'][identity] = signal
            self.watcher.log('grade-dispatch-hold', **signal)

    def hold(self, row, reason, phase='held'):
        row.update(phase=phase, reason=reason, hold_policy_version=HOLD_POLICY_VERSION)
        self.wake(row, reason)
        self.watcher.save()

    def ordinary(self, row, grade=False):
        from lane_watcher import digest

        event = row['event']
        kind = 'grade-finish' if grade else event['kind']
        row.update(phase='skipped', wake_ordinary=kind)
        self.watcher.state['pending'][digest([event['source'], {k: v for k, v in event.items()
                                                               if k != 'source'}])] = dict(event, kind=kind)
        self.watcher.save()

    def observation_report(self, directory, row, spec, run_id):
        def log_route(route):
            self.watcher.log('grade-observer-route', package=spec['package'], run_id=run_id,
                             grade_host=row.get('grade_host'), route=route)

        # A configured stage host supplies the proof. Injected snapshot
        # observers continue to receive their archive through the old route.
        if (row.get('grade_host') and self.observer is observe_snapshot
                and 'observer_base' in self.config and 'observer_pins' in self.config):
            base = Path(self.config['observer_base']).expanduser().resolve()
            pins = self.config['observer_pins']
            try:
                sources = {name: data.decode('utf-8') for name, data in
                           host.pinned_observer_sources(base, pins).items()}
            except (FileNotFoundError, PermissionError, NotADirectoryError, UnicodeDecodeError):
                sources = None
            log_route('in-place')
            try:
                data = self.rpc(row, 'observe_in_place', staging=spec['staging'],
                                pin=row['pin'], run_id=run_id,
                                observer_base=self.config['observer_base'],
                                observer_pins=pins, observer_sources=sources,
                                observer_net_mode=self.config['observer_net_mode'])
            except TypeError as error:
                raise host.Hold('invalid-observer-report') from error
            if isinstance(data, dict) and set(data) == {'report'}:
                return data['report']
            if not isinstance(data, dict) or set(data) != {'unavailable'} or data['unavailable'] is not True:
                raise host.Hold('invalid-observer-report')
        if 'event' in row:
            log_route('snapshot')
        data = self.rpc(row, 'snapshot', **spec, pin=row['pin'])
        return self.observer(directory, self.config, spec['package'], run_id, row['pin'], data['archive'])

    def observation(self, row, spec):
        from lane_watcher import atomic

        directory = self.watcher.directory / 'grade-observations'
        directory.mkdir(exist_ok=True)
        run_id = spec['run_id'] or Path(row['event']['path']).parent.name
        suffix = row['identity'] + '-' + row['hash']
        path = directory / (suffix + '.json')
        try:
            report = self.observation_report(directory, row, spec, run_id)
            if isinstance(report, dict) and report.get('net_isolation') == 'unavailable-fallback':
                self.watcher.log('grade-observer-net-fallback', package=spec['package'], run_id=run_id,
                                 net_isolation='unavailable-fallback')
            if not isinstance(report, dict) or report.get('run_id') != run_id:
                raise host.Hold('invalid-observer-report')
            checks = report_checks(report, 'flags')
            failed_checks = report_checks(report, 'issues')
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            reason = str(error) if isinstance(error, host.Hold) else type(error).__name__
            report = {'status': 'unavailable', 'run_id': run_id, 'issue': reason}
            checks, failed_checks = set(), set()
        atomic(path, report)
        status = report.get('status')
        with (directory / 'PILOT-LOG.md').open('a') as log:
            log.write(f"- {spec['package']} {run_id} [{suffix}.json]({suffix}.json)"
                      f" status={json.dumps(status)} armed={json.dumps(report.get('checks_armed', []))}"
                      f" fired={json.dumps(report.get('checks_fired', []))}"
                      f" flags={json.dumps(sorted(checks))}\n")
            log.flush()
            os.fsync(log.fileno())
        if 'pregrade_scope' in spec:
            armed = report.get('checks_armed')
            if (report.get('pregrade_scope_sha256') != row['hash'] or not isinstance(armed, list)
                    or any(not isinstance(check, str) for check in armed)
                    or not SCOPE_CHECKS.issubset(armed)):
                raise host.Hold('observer-enforcing-check-incomplete')
        if status not in ('complete', 'incomplete') or (status == 'incomplete' and not failed_checks):
            raise host.Hold('observer-unavailable')
        if failed_checks & ENFORCING:
            raise host.Hold('observer-enforcing-check-incomplete')
        if checks & ENFORCING:
            raise host.Hold('observer-' + '+'.join(sorted(checks & ENFORCING)))
        row['observation'] = str(path)
        self.watcher.save()

    def suite_ready(self, row, spec):
        try:
            result = self.rpc(row, 'pregrade_suite', **spec, pin=row['pin'])
        except host.Hold:
            raise
        except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
            raise host.Hold(host.SUITE_UNAVAILABLE) from error
        if result == {'state': 'pass'}:
            return True
        if result != {'state': 'pending'}:
            raise host.Hold(host.SUITE_UNAVAILABLE)
        row['phase'] = 'waiting'
        self.watcher.save()
        return False

    def record_board(self, row):
        try:
            if self.board(self.config, row['spec']['package'], row['attempts'][-1]):
                row['board_recorded'] = True
        except (OSError, ValueError) as error:
            self.wake(row, 'now-update-' + type(error).__name__)
        self.watcher.save()

    def probe(self, row):
        attempt = row['attempts'][-1]
        spec = row['spec']
        try:
            status = self.rpc(row, 'probe', target_host=attempt['host'], **spec,
                              unit=attempt['unit'], seat=attempt['seat'])
        except (OSError, ValueError, subprocess.SubprocessError):
            if self.watcher.clock() >= attempt['deadline']:
                self.hold(row, 'grade-verification-unconfirmed', 'uncertain')
            return
        size = status.get('size', 0)
        if status['status'] == 'active' and status.get('job'):
            previous = attempt.get('sample')
            attempt['sample'] = [status['job'], size]
            if previous and previous[0] == status['job'] and 0 < previous[1] < size:
                attempt.update(status='launched', job=status['job'])
                row['phase'] = 'launched'
                self.watcher.save()
                self.watcher.log('grade-launched', package=spec['package'], **attempt)
                self.record_board(row)
                return
        if status['status'] == 'dead':
            attempt.update(status='dead', job=status.get('job'))
            self.watcher.log('grade-dead', package=spec['package'], **attempt)
            if len(row['attempts']) < 2:
                row['phase'] = 'waiting'
                self.watcher.save()
            else:
                self.hold(row, 'grade-retry-exhausted')
            return
        if status['status'] in ('hash-mismatch', 'unsupported-grade-sandbox'):
            attempt['status'] = status['status']
            reason = 'staging-hash-mismatch' if status['status'] == 'hash-mismatch' else status['status']
            self.hold(row, reason)
        elif status['status'] == 'finished':
            attempt.update(status='finished', job=status.get('job'))
            self.hold(row, 'grade-finished-before-start-verification', 'finished')
        elif status['status'] == 'uncertain' or self.watcher.clock() >= attempt['deadline']:
            self.hold(row, 'grade-verification-unconfirmed', 'uncertain')
        else:
            self.watcher.save()

    def drain(self, conveyor):
        if self.fix_router is not None:
            try:
                self.fix_router.tick()
            except Exception as error:
                self.watcher.log('fix-route-failed', error=type(error).__name__)
        pending = {}
        fix_finishes = []
        for row in self.jobs.values():
            phase = row['phase']
            if phase == 'claimed':
                self.hold(row, 'grade-launch-claim-unconfirmed', 'uncertain')
            elif phase == 'submitted':
                self.probe(row)
            elif phase == 'launched' and not row.get('board_recorded'):
                self.record_board(row)
            elif phase not in TERMINAL:
                source = self.sources[row['event']['source']]
                pending.setdefault(source.get('host'), []).append(row)
        submissions_pending = any(row['phase'] == 'submitted' for row in self.jobs.values())
        for rows in pending.values():
            jobs = {row['identity']: {'root': self.sources[row['event']['source']]['path'],
                                    'status': row['event']['path']} for row in rows}
            try:
                discoveries = self.rpc(rows[0], 'discover_many', jobs=jobs)['jobs']
            except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
                for row in rows:
                    self.wake(row, 'job-discovery-' + type(error).__name__)
                self.watcher.save()
                continue
            for row in rows:
                # Old pre-send holds can re-enter once after outstanding
                # submissions have been reconciled. Require completed
                # staging and observation, and proof of no unresolved send.
                attempts = row['attempts']
                if (row['phase'] == 'held' and 'hold_policy_version' not in row
                        and row.get('pin') and row.get('observation')
                        and (not attempts or len(attempts) == 1 and attempts[0]['status'] == 'dead')):
                    if submissions_pending:
                        continue
                    row.update(phase='waiting', hold_policy_version=HOLD_POLICY_VERSION)
                    row.pop('reason', None)
                    self.watcher.save()
                try:
                    self.process(row, discoveries[row['identity']], conveyor, fix_finishes)
                except host.Hold as error:
                    self.hold(row, str(error))
                except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
                    self.hold(row, 'grade-dispatch-' + type(error).__name__)

        # Give regular grade submissions first claim on free seats in this poll.
        for row, found, source in fix_finishes:
            self.consider_fix(row, found, source, conveyor)

    def consider_fix(self, row, found, source, conveyor):
        try:
            self.fix_router.consider(row, found, source, conveyor)
        except Exception as error:
            self.watcher.log('fix-route-failed', error=type(error).__name__)

    def process(self, row, found, conveyor, fix_finishes=None):
        source = self.sources[row['event']['source']]
        if 'error' in found:
            raise host.Hold(found['error'])
        if found.get('skip'):
            self.ordinary(row, grade=found.get('grade', False))
            if self.fix_router is not None and found.get('grade'):
                if fix_finishes is None:
                    self.consider_fix(row, found, source, conveyor)
                else:
                    fix_finishes.append((row, found, source))
            return
        if conveyor is None:
            self.wake(row, 'conveyor-inventory-unavailable')
            self.watcher.save()
            return
        machine = CONVEYOR_MACHINE.get(source.get('host'))
        records = [record for record in conveyor if record['machine'] == machine]
        work_matches = [record for record in records if host.canonical(record['work_dir']) == found['stream']]
        if work_matches and all(record.get('driver') != 'external' for record in work_matches):
            self.ordinary(row)
            return
        build_job = Path(row['event']['path']).parent
        if len(work_matches) == 1:
            admission = self.dispatch_admission(machine, found['stream'], record=work_matches[0], build_job=build_job)
            if not admission['enrolled']:
                self.ordinary(row)
                return
        if row['phase'] == 'held' and row.get('reason', '').startswith('conveyor-admission-'):
            row['phase'] = 'waiting'
        raw = found.get('raw')
        current_hash = hashlib.sha256(raw.encode()).hexdigest() if raw is not None else None
        recovered_status = row.get('reason') == 'build-status-not-successful' and found['successful']
        if (row['phase'] == 'held' and row.get('hash', '') == current_hash
                and not recovered_status):
            return
        if current_hash != row.get('hash'):
            row.pop('pin', None)
            row.pop('grade_host', None)
            row.pop('observation', None)
            row.pop('spec', None)
            row['attempts'] = []
        row['hash'] = current_hash
        if raw is None:
            raise host.Hold('missing-follow-on')
        if not row['attempts'] and current_hash in row.get('attempted_hashes', []):
            raise host.Hold('follow-on-hash-already-attempted')
        spec = parse_spec(raw, source['grade_builder_seat'], self.config['staging_root'])
        matching = [record for record in records if record['package_id'] == spec['package']]
        if spec['route'] != 'seat' or (matching and all(record.get('driver') != 'external' for record in matching)):
            self.ordinary(row)
            return
        mapped = matching[0] if len(matching) == 1 else None
        if len(matching) > 1 or (work_matches and mapped not in work_matches):
            raise host.Hold('conveyor-admission-identity-mismatch')
        if len(work_matches) != 1 and (mapped is not None or self.conveyor_source is not None):
            admission = self.dispatch_admission(machine, found['stream'], record=mapped, build_job=build_job)
            if admission['mapped'] and not admission['enrolled']:
                self.ordinary(row)
                return
        if not found['successful']:
            raise host.Hold('build-status-not-successful')
        if spec['inputs'] is None and 'input_sidecar' in found:
            spec['inputs'] = json.loads(found['input_sidecar'])
        row['spec'] = spec
        builder_host = source.get('host')
        grade_host, pin = row.get('grade_host', builder_host), row.get('pin')
        if pin is None:
            grade_host, pin = self.resolve_grade_host(row, spec, builder_host)
        if mapped is not None and CONVEYOR_MACHINE.get(grade_host) != machine:
            raise host.Hold('conveyor-admission-grade-host-mismatch')
        args = dict(spec, stream=found['stream'], pin=pin)
        if not row.get('observation'):
            if pin is None and grade_host != builder_host:
                # The alternate may not be able to read the builder's stream.
                probe = self.rpc(row, 'staging_probe', target_host=builder_host,
                                 include_source_inventory=True, **args)
                inventory = probe['source_inventory']
                args.update(inputs=inventory['inputs'], source_hashes=inventory['hashes'])
            row['pin'] = self.rpc(row, 'stage', target_host=grade_host, **args)['pin']
            row['grade_host'] = grade_host
            self.watcher.save()
            self.observation(row, spec)
        if not row['attempts'] and any(other is not row
                and other['phase'] in {'claimed', 'submitted', 'waiting', 'launched', 'finished', 'uncertain'}
                and other.get('attempts')
                and other['attempts'][-1]['host'] == grade_host
                and host.canonical(other.get('spec', {}).get('staging')) == spec['staging']
                for other in self.jobs.values()):
            raise host.Hold('grade-staging-already-claimed')
        if 'pregrade_suite' in spec and not self.suite_ready(row, spec):
            return
        excluded = set(spec['excluded']) | {attempt['seat'] for attempt in row['attempts']}
        excluded.update(other['attempts'][-1]['seat'] for other in self.jobs.values()
                        if other['phase'] in ('claimed', 'submitted')
                        and other['attempts'][-1]['host'] == grade_host)
        seats = sorted(set(self.config['seats']) - excluded)
        seat = self.rpc(row, 'free_seat', seats=seats)['seat']
        if seat is None:
            if row['phase'] != 'waiting':
                self.wake(row, 'no-independent-grade-seat-free')
            row['phase'] = 'waiting'
            self.watcher.save()
            return
        if seat not in seats:
            raise host.Hold('grade-seat-outside-selection')
        self.rpc(row, 'stage', **dict(args, pin=row['pin']))
        number = len(row['attempts']) + 1
        unit_id = host.sha((row['identity'] + row['hash']).encode())[:32]
        attempt = {'unit': f'lane-grade-{unit_id}-{number}', 'seat': seat,
                   'host': grade_host, 'status': 'claimed', 'sandbox': spec['sandbox'],
                   'deadline': self.watcher.clock() + self.config.get('verify_seconds', 120)}
        if mapped is not None:
            self.dispatch_admission(machine, spec['staging'], record=mapped, build_job=build_job,
                                    host=CONVEYOR_MACHINE.get(grade_host), seat=seat,
                                    unit=attempt['unit'] + '.service')
        row['attempts'].append(attempt)
        previous_hashes = row.setdefault('attempted_hashes', [])
        if row['hash'] not in previous_hashes:
            previous_hashes.append(row['hash'])
        row['phase'] = 'claimed'
        self.watcher.save()
        try:
            launch_args = dict(spec, pin=row['pin'], unit=attempt['unit'], seat=seat)
            if mapped is not None:
                launch_args['dispatch_mapped'] = True
            self.rpc(row, 'launch', **launch_args)
        except host.Hold as error:
            reason = str(error)
            if reason == 'staging-hash-mismatch':
                attempt['status'] = 'hash-mismatch'
                self.hold(row, 'staging-hash-mismatch')
            elif 'pregrade_suite' in spec and (
                    reason.startswith('suite-') or reason.partition(':')[0] == 'results-suite-count-discrepancy'):
                attempt['status'] = 'suite-refused'
                self.hold(row, reason)
            else:
                self.hold(row, 'grade-launch-claim-unconfirmed', 'uncertain')
            return
        except (OSError, ValueError, subprocess.SubprocessError):
            self.hold(row, 'grade-launch-claim-unconfirmed', 'uncertain')
            return
        attempt['status'] = 'submitted'
        row['phase'] = 'submitted'
        self.watcher.save()
