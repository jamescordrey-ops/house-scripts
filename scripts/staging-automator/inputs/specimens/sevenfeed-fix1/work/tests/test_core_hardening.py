"""Core hardening replays: scratch files and simulated subprocesses only."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import conveyor as c
import lane_ctl
from tests.test_conveyor import Scratch


_BRIEF_SCRATCH = tempfile.TemporaryDirectory(dir='/tmp', prefix='conveyor-fixture-briefs-')
_BRIEF_ROOT = Path(_BRIEF_SCRATCH.name)
_FIXTURE_BRIEFS = {}
for _stage in ('build', 'grade'):
    _brief = _BRIEF_ROOT / (_stage + '.md')
    _brief.write_text('# readable ' + _stage + ' fixture brief\n')
    _FIXTURE_BRIEFS[_stage] = (str(_brief), hashlib.sha256(_brief.read_bytes()).hexdigest())


def record(name='pkg', machine='handheld', grade=True):
    def order(stage):
        brief_path, brief_sha256 = _FIXTURE_BRIEFS[stage]
        return {'brief_path': brief_path, 'brief_sha256': brief_sha256,
                'dependencies': [{'path': 'input', 'sha256': 'b' * 64}],
                'result_paths': ['RESULTS.md', 'artifact'] if stage == 'build' else ['GRADE.md']}
    return {'package_id': name, 'driver': 'windmill', 'machine': machine,
            'sandbox': 'workspace-write', 'model': 'gpt-6.2-sol', 'effort': 'medium',
            'timeout_s': 100, 'grade_follows': grade, 'seat_pool': [1, 2, 3, 4, 5],
            'work_dir': '/scratch/work', 'state': 'queued',
            'work_orders': {stage: order(stage) for stage in (['build', 'grade'] if grade else ['build'])}}


def launch(cfg, now=100):
    return {'ok': True, 'attempt_id': cfg['attempt_id'], 'seat': cfg['seat'],
            'job_id': cfg['attempt_id'], 'job_dir': '/scratch/job', 'unit': 'test.service',
            'lane_key': cfg['machine'] + '/codex/seat' + str(cfg['seat']),
            'launched_at': now, 'checks': []}


def meta(line=None):
    return {'exists': True, 'size': 12, 'sha256': 'c' * 64, 'first_line': line, 'mtime': 10_000}


def evidence(finished=False):
    return {'ok': True, 'unit_state': 'inactive' if finished else 'active', 'tmux_alive': False,
            'files': {'status.txt': {'exists': False},
                      'result.txt': meta('ordinary') if finished else {'exists': False},
                      'transcript.txt': meta('transcript')},
            'stage_result': meta('ordinary') if finished else {'exists': False},
            'deliverables': {n: meta('ordinary') if finished else {'exists': False}
                             for n in ['RESULTS.md', 'artifact']}, 'rollout': {}}


class CoreTests(Scratch):
    fixture_briefs = _FIXTURE_BRIEFS

    def setUp(self):
        super().setUp()
        self.now = 100
        self.calls = []
        self.transport_failures = set()
        self.timeout = set()
        self.lane_fail = set()
        for name, value in [('BREAKER', {}), ('ROUTE_ENABLED', {'handheld': True, 'pc': True}),
                            ('BREAKER_COOLDOWN_SECONDS', 10)]:
            ctx = patch.object(c, name, value)
            ctx.start()
            self.addCleanup(ctx.stop)
        old = os.umask(0o007)
        self.addCleanup(os.umask, old)
        real_atomic = c.atomic

        def atomic(path, value):
            if path == Path('/shadow/conveyor-latest.json'):
                path = self.root / 'shadow.json'
            self.assertTrue(path.is_relative_to(self.root))
            real_atomic(path, value)

        ctx = patch.object(c, 'atomic', side_effect=atomic)
        ctx.start()
        self.addCleanup(ctx.stop)
        ctx = patch.object(c.time, 'time', side_effect=lambda: self.now)
        ctx.start()
        self.addCleanup(ctx.stop)
        ctx = patch.object(c.subprocess, 'run', side_effect=self.ssh)
        ctx.start()
        self.addCleanup(ctx.stop)
        self.ssh_mock = ctx

    def ssh(self, argv, **kw):
        machine = next(m for m in c.ROUTES if c.LAN_HOSTS[m] in argv or c.TAILSCALE_HOSTS[m] in argv)
        self.calls.append(machine)
        if machine in self.timeout:
            raise subprocess.TimeoutExpired(argv, kw['timeout'])
        rc = 255 if machine in self.transport_failures else 7 if machine in self.lane_fail else 0
        return subprocess.CompletedProcess(argv, rc, '{}', 'simulated failure')

    def transport(self, cfg):
        c.run_program('scratch simulated lane', cfg['machine'])
        return launch(cfg, self.now) if cfg['op'] == 'launch' else evidence()

    def cycle(self):
        with patch.object(c, 'remote', side_effect=self.with_brief(self.transport)):
            return c.cycle()

    def save(self, p):
        path = self.root / 'packages' / (p['package_id'] + '.json')
        path.write_text(json.dumps(p, indent=3) + '\n')
        return path

    def running(self, grade=True):
        p = record(grade=grade)
        w = p['work_orders']['build']
        cfg = c.configuration(p, 'build', 1)
        cfg['attempt_id'] = 'original-build-1'
        job = launch(cfg, 0)
        w.update(job=job, attempts=[copy.deepcopy(job)], dead_attempts=[], state='running',
                 activity_signature=json.dumps({'transcript': 'c' * 64, 'rollout': {}}, sort_keys=True),
                 last_growth_at=0)
        p['state'] = 'building'
        return p

    def finish(self, p, ev):
        self.save(p)
        with patch.object(c, 'remote', return_value=ev) as remote:
            c.drive(p, set())
        self.assertEqual(remote.call_count, 1)
        self.assertEqual(remote.call_args.args[0]['op'], 'probe')

    def register(self, p):
        # Same validate / compute / carried-pin refusal / store / atomic order as register.py.
        c.validate(p)
        pin = c.work_order_pin(p)
        if 'work_order_pin' in p and p['work_order_pin'] != pin:
            raise ValueError('work_order_pin mismatch')
        p['work_order_pin'] = pin
        p.setdefault('state', 'queued')
        c.atomic(self.root / 'packages' / (p['package_id'] + '.json'), p)
        return p

    def test_shipped_constants(self):
        # Read a fresh module namespace so fixture overrides do not mask defaults.
        namespace = {'__file__': c.__file__, '__name__': 'shipped'}
        exec(compile(Path(c.__file__).read_text(), c.__file__, 'exec'), namespace)
        self.assertEqual(namespace['ROUTE_ENABLED'], {'handheld': True, 'pc': True})
        for key, value in [('BREAKER_FAILURE_THRESHOLD', 2), ('BREAKER_COOLDOWN_SECONDS', 120),
                           ('TRANSPORT_TIMEOUT_SECONDS', 45)]:
            self.assertEqual(namespace[key], value)

    def test_ssh_options_and_runtime_timeout(self):
        with patch.object(c.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '{}', '')) as run:
            with patch.object(c, 'TRANSPORT_TIMEOUT_SECONDS', 3):
                c.run_program('pass')
        argv = run.call_args.args[0]
        self.assertIn('ConnectTimeout=8', argv)
        self.assertIn('ServerAliveInterval=5', argv)
        self.assertIn('ServerAliveCountMax=3', argv)
        self.assertEqual(run.call_args.kwargs['timeout'], 3)

    def test_breaker_failure_cooldown_half_open_and_recovery(self):
        paths = [self.save(record(n, m, False)) for n, m in
                 [('a', 'handheld'), ('b', 'handheld'), ('c', 'handheld'), ('y', 'pc'), ('z', 'pc')]]
        self.transport_failures.add('handheld')
        counts = []
        for now in (100, 101, 110, 111, 119):
            self.now = now
            before = len(self.calls)
            frozen = [p.read_bytes() for p in paths[:3]] if now in (101, 111, 119) else None
            self.cycle()
            calls = self.calls[before:]
            counts.append((calls.count('handheld'), calls.count('pc')))
            if frozen is not None:
                self.assertEqual([p.read_bytes() for p in paths[:3]], frozen)
        self.assertEqual(counts, [(4, 2), (0, 2), (2, 2), (0, 2), (0, 2)])
        self.assertEqual(c.BREAKER['handheld']['opened_at'], 110)
        for path in paths[:3]:
            p = json.loads(path.read_text())
            self.assertEqual(p['state'], 'queued')
            self.assertFalse(p['work_orders']['build'].get('attempts'))
            self.assertFalse(p['work_orders']['build'].get('dead_attempts'))
        self.transport_failures.clear()
        self.now = 120
        before = len(self.calls)
        self.cycle()
        self.assertEqual(self.calls[before:].count('handheld'), 1)
        self.assertIsNone(c.BREAKER['handheld']['opened_at'])
        self.now = 121
        before = len(self.calls)
        self.cycle()
        self.assertEqual(self.calls[before:].count('handheld'), 3)
        self.assertTrue(all(json.loads(p.read_text())['state'] == 'building' for p in paths))

    def test_success_resets_consecutive_failures_and_lane_exit_does_not_feed(self):
        self.transport_failures.add('handheld')
        with self.assertRaises(c.TransportError):
            c.run_program('pass')
        self.transport_failures.clear()
        self.lane_fail.add('handheld')
        with self.assertRaises(RuntimeError) as err:
            c.run_program('pass')
        self.assertNotIsInstance(err.exception, c.TransportError)
        self.assertEqual(c.BREAKER['handheld']['failures'], 1)
        self.lane_fail.clear()
        c.run_program('pass')
        self.assertEqual(c.BREAKER['handheld']['failures'], 0)

    def test_unreachable_launch_and_timeout_reconcile_same_intent(self):
        # This test covers launch-failure reconciliation. Keep its registered
        # brief readable so it does not exercise brief-unavailable behavior.
        readable_brief = self.root / 'reconciliation-build-brief.md'
        readable_brief.write_text('# reconciliation fixture brief\n')
        readable_brief_sha = hashlib.sha256(readable_brief.read_bytes()).hexdigest()
        for failure in (self.transport_failures, self.timeout):
            with self.subTest(timeout=failure is self.timeout):
                c.BREAKER.clear()
                p = record(grade=False)
                p['work_orders']['build']['brief_path'] = str(readable_brief)
                p['work_orders']['build']['brief_sha256'] = readable_brief_sha
                path = self.save(p)
                failure.add('handheld')
                self.cycle()
                p = json.loads(path.read_text())
                w = p['work_orders']['build']
                intent = copy.deepcopy(w['intent'])
                self.assertFalse(w.get('attempts'))
                self.assertFalse(w.get('dead_attempts'))
                self.assertEqual(p['state'], 'queued')
                self.cycle()
                p = json.loads(path.read_text())
                self.assertEqual(p['work_orders']['build']['intent'], intent)
                failure.clear()
                self.now += 11
                self.cycle()
                p = json.loads(path.read_text())
                self.assertEqual(p['state'], 'building')
                self.assertEqual(p['work_orders']['build']['attempts'][0]['attempt_id'], intent['attempt_id'])
                self.assertNotIn('intent', p['work_orders']['build'])

    def test_unreachable_probe_and_timeout_never_observe_or_consume(self):
        for failure in (self.transport_failures, self.timeout):
            with self.subTest(timeout=failure is self.timeout):
                c.BREAKER.clear()
                p = self.running(False)
                path = self.save(p)
                w = copy.deepcopy(p['work_orders']['build'])
                failure.add('handheld')
                for now in (1000, 2000, 3000):
                    self.now = now
                    with patch.object(c, 'observe', side_effect=AssertionError('outage must not observe')):
                        self.cycle()
                    p = json.loads(path.read_text())
                    self.assertEqual(p['state'], 'building')
                    for key in ('job', 'attempts', 'dead_attempts', 'intent'):
                        self.assertEqual(p['work_orders']['build'].get(key), w.get(key))
                failure.clear()
                self.now = 3011
                # The recovery probe resumes the same job. Patch observe to isolate outage accounting.
                with patch.object(c, 'observe', return_value='running') as observe:
                    self.cycle()
                self.assertEqual(observe.call_count, 1)
                p = json.loads(path.read_text())
                self.assertEqual(p['work_orders']['build']['job'], w['job'])
                self.assertEqual(p['work_orders']['build']['attempts'], w['attempts'])
                self.assertEqual(p['work_orders']['build']['dead_attempts'], [])

    def test_lane_failure_keeps_existing_bookkeeping_and_preflight_blocks(self):
        path = self.save(record(grade=False))
        self.lane_fail.add('handheld')
        self.cycle()
        p = json.loads(path.read_text())
        self.assertEqual(p['state'], 'queued')
        self.assertIn('rc=7', p['probe_error'])
        self.assertIn('intent', p['work_orders']['build'])
        self.assertNotIn('handheld', c.BREAKER)
        self.lane_fail.clear()
        with patch.object(c, 'remote', return_value={'ok': False, 'error_class': 'preflight', 'reason': 'driver absent'}):
            c.drive(p, set())
        self.assertEqual(p['state'], 'blocked')
        self.assertEqual(p['blocked_reason'], 'driver absent')

    def test_disabled_route_is_byte_unchanged_and_direct_drive_refuses(self):
        p = record('a')
        path = self.save(p)
        other = self.save(record('z', 'pc', False))
        before = path.read_bytes()
        c.ROUTE_ENABLED['handheld'] = False
        for _ in range(3):
            self.cycle()
            self.assertEqual(path.read_bytes(), before)
        with patch.object(c, 'remote', side_effect=AssertionError('disabled route')):
            original = copy.deepcopy(p)
            c.drive(p, set())
            self.assertEqual(p, original)
        self.assertEqual(self.calls, ['pc'] * 3)
        self.assertEqual(json.loads(other.read_text())['state'], 'building')

    def test_blocked_all_carriers_first_match_and_no_grade(self):
        for carrier in ('stage_result', 'job', 'RESULTS.md', 'artifact'):
            for grade in (False, True):
                with self.subTest(carrier=carrier, grade=grade):
                    p, ev = self.running(grade), evidence(True)
                    target = (ev['stage_result'] if carrier == 'stage_result' else
                              ev['files']['result.txt'] if carrier == 'job' else ev['deliverables'][carrier])
                    target['first_line'] = '  BLOCKED: missing input  '
                    before = copy.deepcopy(p['work_orders'].get('grade'))
                    self.finish(p, ev)
                    self.assertEqual(p['state'], 'blocked')
                    self.assertEqual(p['blocked_reason'], 'BLOCKED: missing input')
                    self.assertFalse(p.get('awaiting_five'))
                    self.assertEqual(p['work_orders'].get('grade'), before)
                    with patch.object(c, 'remote', side_effect=AssertionError('parked')):
                        c.drive(p, set())
        p, ev = self.running(), evidence(True)
        ev['stage_result']['first_line'] = ' BLOCKED: first '
        ev['files']['result.txt']['first_line'] = 'BLOCKED: second'
        self.finish(p, ev)
        self.assertEqual(p['blocked_reason'], 'BLOCKED: first')

    def test_ordinary_or_empty_first_lines_bind_in_declared_order(self):
        p, ev = self.running(), evidence(True)
        ev['stage_result']['first_line'] = None
        ev['files']['result.txt']['first_line'] = ''
        self.finish(p, ev)
        self.assertEqual(p['state'], 'built')
        grade = p['work_orders']['grade']
        self.assertEqual(grade['dependencies'][1:], grade['bound_dependencies'])
        self.assertEqual([d['path'] for d in grade['bound_dependencies']], ['RESULTS.md', 'artifact'])

    def test_grade_blocked_line_still_awaits_five(self):
        p = self.running()
        p['state'] = 'grading'
        p['work_orders']['grade'].update(copy.deepcopy(p['work_orders']['build']))
        ev = evidence(True)
        ev['stage_result']['first_line'] = 'BLOCKED: grade concern'
        self.finish(p, ev)
        self.assertEqual(p['state'], 'grading')
        self.assertTrue(p['awaiting_five'])

    def test_registration_pin_and_each_tampered_field_parks_before_transport(self):
        original = self.register(record())
        self.assertEqual(original['work_order_pin'], c.work_order_pin(json.loads(self.path.read_text())))
        mutations = [lambda p: p.update(sandbox='danger-full-access'),
                     lambda p: p.update(model='gpt-6.1-terra'),
                     lambda p: p['work_orders']['grade'].update(model='gpt-6.2-astra'),
                     lambda p: p.update(timeout_s=101), lambda p: p.update(work_dir='/other'),
                     lambda p: p.update(seat_pool=[2, 3]),
                     lambda p: p['work_orders']['build'].update(brief_sha256='d' * 64),
                     lambda p: p['work_orders']['grade']['dependencies'][0].update(sha256='e' * 64),
                     lambda p: p['work_orders']['build'].update(dependencies=[])]
        for mutate in mutations:
            p = copy.deepcopy(original)
            mutate(p)
            with patch.object(c, 'remote', side_effect=AssertionError('tampered pin')) as remote:
                c.drive(p, set())
                c.drive(p, set())
            remote.assert_not_called()
            self.assertEqual(p['state'], 'blocked')
            self.assertIn('work_order_pin mismatch', p['blocked_reason'])
        altered = copy.deepcopy(original)
        altered['timeout_s'] += 1
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            self.register(altered)

    def test_pin_survives_binding_and_grade_launch_in_other_work_dir(self):
        p = self.running()
        p['work_orders']['grade']['work_dir'] = '/scratch/grade'
        self.register(p)
        pin = p['work_order_pin']
        self.finish(p, evidence(True))
        self.assertEqual(c.work_order_pin(p), pin)
        grade = p['work_orders']['grade']
        self.assertTrue(all('source_path' in d for d in grade['bound_dependencies']))
        with patch.object(c, 'remote', side_effect=lambda cfg: launch(cfg)) as remote:
            c.drive(p, set())
        self.assertEqual(remote.call_args.args[0]['work_order_id'], 'pkg-grade')
        self.assertEqual(p['state'], 'grading')
        self.assertEqual(c.work_order_pin(p), pin)

    def test_pin_refuses_missing_altered_reordered_and_unreceipted_pairs(self):
        original = self.running()
        original['work_orders']['grade']['dependencies'].append({'path': 'other', 'sha256': 'd' * 64})
        self.register(original)
        self.finish(original, evidence(True))
        mutations = [lambda w: w['dependencies'].pop(0),
                     lambda w: w['dependencies'][0].update(path='edited'),
                     lambda w: w['dependencies'].reverse(),
                     lambda w: w['dependencies'].append({'path': 'extra', 'sha256': 'e' * 64}),
                     lambda w: w['dependencies'].pop(),
                     lambda w: w['bound_dependencies'].pop(),
                     lambda w: w['bound_dependencies'].append({'path': 'absent', 'sha256': 'f' * 64}),
                     lambda w: w['dependencies'][-1].update(source_path='/changed')]
        for mutate in mutations:
            p = copy.deepcopy(original)
            mutate(p['work_orders']['grade'])
            with patch.object(c, 'remote', side_effect=AssertionError('tampered dependency')):
                c.drive(p, set())
            self.assertEqual(p['state'], 'blocked')
            self.assertIn('mismatch', p['blocked_reason'])

    def test_legacy_has_no_pin_minted_and_runtime_fields_are_unpinned(self):
        p = record(grade=False)
        self.save(p)
        with patch.object(c, 'remote', side_effect=self.with_brief(launch)):
            c.drive(p, set())
        self.assertEqual(p['state'], 'building')
        self.assertNotIn('work_order_pin', p)
        self.register(p)
        pin = p['work_order_pin']
        p.update(probe_error='noise', updated_at=999)
        p['work_orders']['build']['attempts'].append({'runtime': True})
        self.assertEqual(pin, c.work_order_pin(p))

    def test_umask_and_new_files_have_no_world_bits(self):
        self.save(record(grade=False))
        self.cycle()
        actual = os.umask(0o007)
        self.assertEqual(actual, 0o007)
        for path in self.root.rglob('*'):
            if path.name != 'packages':  # Created by the scratch fixture before cycle.
                self.assertEqual(path.stat().st_mode & 0o007, 0, path)

    def test_probe_first_line_evidence_absent_empty_and_non_utf8(self):
        home = self.root / 'home'
        work = self.root / 'work'
        jobdir = self.root / 'job'
        for path in (home, work, jobdir):
            path.mkdir()
        (jobdir / 'result.txt').write_bytes(b' BLOCKED: job\nsecond line\n')
        (jobdir / 'transcript.txt').write_bytes(b'')
        staged = work / '.codex-rc-test'
        staged.mkdir()
        (staged / 'result.txt').write_bytes(b'BLOCKED: staged\nnext')
        (work / 'RESULTS.md').write_bytes(b'BLOCKED: artifact\nnext')
        (work / 'binary').write_bytes(b'\xff\n')
        cfg = {'op': 'probe', 'machine': 'handheld', 'seat': 1, 'work_dir': str(work),
               'result_paths': ['RESULTS.md', 'absent', 'binary'],
               'job': {'job_id': 'test', 'job_dir': str(jobdir), 'unit': 'fixture', 'launched_at': 0}}
        with patch.object(lane_ctl, 'run', return_value=subprocess.CompletedProcess([], 0, 'inactive', '')):
            ev = lane_ctl.action(cfg, home, self.root)
        self.assertEqual(ev['stage_result']['first_line'], 'BLOCKED: staged')
        self.assertEqual(ev['files']['result.txt']['first_line'], ' BLOCKED: job')
        self.assertIsNone(ev['files']['status.txt']['first_line'])
        self.assertIsNone(ev['files']['transcript.txt']['first_line'])
        self.assertEqual(ev['deliverables']['RESULTS.md']['first_line'], 'BLOCKED: artifact')
        self.assertIsNone(ev['deliverables']['absent']['first_line'])
        self.assertEqual(ev['deliverables']['binary']['first_line'], '\ufffd')


if __name__ == '__main__':
    unittest.main()
