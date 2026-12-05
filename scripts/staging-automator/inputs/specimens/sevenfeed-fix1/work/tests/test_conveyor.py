import copy
import fcntl
import hashlib
import functools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import conveyor

SOURCE = Path(__file__).resolve().parents[1]


class Scratch(unittest.TestCase):
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        transport = cls.__dict__.get('transport')
        if transport is not None:
            # Subclasses install their own drive/launch doubles after setUp.
            # Keep registration observations on this sealed scratch handler.
            @functools.wraps(transport)
            def serve(self, cfg):
                if cfg.get('op') == 'external-probe' and cfg.get('mode') == 'registration-staging':
                    if hasattr(self, 'calls'):
                        self.calls.append(copy.deepcopy(cfg))
                    return self.scratch_transport(cfg)
                return transport(self, cfg)
            cls.transport = serve

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(self.temp.cleanup)
        self.scratch_root = Path(self.temp.name)
        self.root = self.scratch_root / 'queue'
        self.root.mkdir()
        (self.root / 'packages').mkdir()
        self.path = self.root / 'packages/pkg.json'
        self.root_patch = patch.object(conveyor, 'ROOT', self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        # ADDENDUM-9: copy only the named trusted fixture briefs into this root.
        from tests.test_core_hardening import _FIXTURE_BRIEFS
        self.scratch_mappings = {'/scratch': self.scratch_root / 'mapped/scratch'}
        self.staged_hashes = []
        for source, expected in getattr(self, 'fixture_briefs', _FIXTURE_BRIEFS).values():
            target = self.scratch_root / 'mapped' / Path(source).relative_to('/')
            target.parent.mkdir(parents=True, exist_ok=True)
            content = Path(source).read_bytes()
            target.write_bytes(content)
            source_hash = hashlib.sha256(content).hexdigest()
            staged_hash = hashlib.sha256(target.read_bytes()).hexdigest()
            self.assertEqual(source_hash, expected)
            self.assertEqual(staged_hash, source_hash)
            self.scratch_mappings[source] = target
            self.staged_hashes.append({'source': source, 'staged': str(target),
                                       'source_sha256': source_hash, 'staged_sha256': staged_hash})
        print('STAGING_HASHES=' + json.dumps(self.staged_hashes, sort_keys=True))
        self.network = patch.object(conveyor, 'remote', side_effect=self.scratch_transport)
        self.network.start()
        self.addCleanup(self.network.stop)

    def scratch_path(self, value):
        path = Path(value)
        if not path.is_absolute():
            raise AssertionError('outside scratch: relative transport root')
        if not path.is_relative_to(self.scratch_root):
            for source, target in self.scratch_mappings.items():
                if path == Path(source) or path.is_relative_to(Path(source)):
                    path = target / path.relative_to(source)
                    break
            else:
                raise AssertionError('outside scratch: ' + str(path))
        resolved = path.resolve()
        if not resolved.is_relative_to(self.scratch_root.resolve()):
            raise AssertionError('outside scratch: ' + str(resolved))
        return str(path)

    def with_brief(self, transport):
        """Keep a focused launch/probe mock while serving shared reads offline."""
        def serve(cfg):
            if cfg['op'] in ('preflight-brief', 'chief-stream-read'):
                return self.scratch_transport(cfg)
            return transport(cfg)
        return serve

    def scratch_transport(self, cfg):
        import lane_ctl
        if not (cfg.get('op') in ('verify-manifest', 'preflight-brief', 'chief-stream-read') or
                (cfg.get('op') == 'external-probe' and cfg.get('mode') == 'registration-staging')):
            raise AssertionError('unsupported scratch operation')
        # Check descendants too: snapshot walks and carrier reads may follow links.
        for path in self.scratch_root.rglob('*'):
            if path.is_symlink():
                self.scratch_path(str(path))
        if cfg['op'] == 'chief-stream-read':
            if (set(cfg) != {'op', 'machine', 'chief', 'bounded', 'page'}
                    or type(cfg['machine']) is not str or type(cfg['chief']) is not str
                    or (cfg['machine'], cfg['chief']) not in conveyor.chief_ingest.HOMES
                    or cfg['bounded'] is not True or type(cfg['page']) is not int or cfg['page'] != 0):
                raise AssertionError('unsupported scratch operation')
            # Empty observation only: no real source path, record, or ring.
            return {'snapshot': {
                'state': {'last_reading': 0, 'attributed': 0, 'running': []},
                'state_mark': [0, 0, 'a' * 64], 'launches_mark': [0, 0, 'b' * 64],
                'launches': [], 'reports': [],
            }}
        cfg = copy.deepcopy(cfg)
        if cfg['op'] == 'preflight-brief':
            cfg['work_dir'] = self.scratch_path(cfg['work_dir'])
            cfg['brief_path'] = self.scratch_path(str(Path(cfg['work_dir']) / cfg['brief_path']))
            return lane_ctl.action(cfg, self.root, self.root)
        if cfg['op'] == 'verify-manifest':
            cfg['work_dir'] = self.scratch_path(cfg['work_dir'])
            cfg['manifest_path'] = self.scratch_path(cfg['manifest_path'])
            manifest = json.loads(Path(cfg['manifest_path']).read_text())
            if isinstance(manifest, dict):
                for name in manifest:
                    self.scratch_path(str(Path(cfg['work_dir']) / name))
            return lane_ctl.action(cfg, self.root, self.root)
        record = cfg['record']
        for obj in [record, *record.get('work_orders', {}).values()]:
            for key in ('work_dir', 'brief_path', 'job_root', 'manifest_path'):
                if key in obj and Path(obj[key]).is_absolute():
                    obj[key] = self.scratch_path(obj[key])
            if 'result_paths' in obj:
                obj['result_paths'] = [self.scratch_path(x) if Path(x).is_absolute() else x
                                       for x in obj['result_paths']]
            for field in ('dependencies', 'bound_dependencies'):
                entries = obj.get(field, [])
                if isinstance(entries, list):
                    for dep in entries:
                        for key in ('path', 'source_path'):
                            if dep.get(key) and Path(dep[key]).is_absolute():
                                dep[key] = self.scratch_path(dep[key])
        # Relative paths may carry traversal too. Resolve each against the root
        # production uses before allowing lane_ctl to observe it.
        work = Path(record['work_dir'])
        build_work = Path(record['work_orders'].get('build', {}).get('work_dir', work))
        for order in record.get('work_orders', {}).values():
            order_work = Path(order.get('work_dir', work))
            for key in ('manifest_path', 'brief_path'):
                if key in order:
                    target = self.scratch_path(str(order_work / order[key]))
                    if key == 'manifest_path' and Path(target).is_file():
                        try:
                            manifest = json.loads(Path(target).read_text())
                        except (OSError, ValueError):
                            manifest = None  # The real observer reports unreadable/invalid manifests.
                        if isinstance(manifest, dict):
                            for name in manifest:
                                self.scratch_path(str(build_work / name))
            for name in order.get('result_paths', []):
                self.scratch_path(str(order_work / name))
            for dep in order.get('dependencies', []):
                self.scratch_path(str(order_work / dep['path']))
                if dep.get('source_path'):
                    self.scratch_path(str(build_work / dep['source_path']))
        return lane_ctl.action(cfg, self.root, self.root)

    def record(self, **fields):
        p = {'package_id': 'pkg', 'state': 'queued', 'driver': 'windmill', 'work_orders': {}}
        p.update(fields)
        self.path.write_text(json.dumps(p, indent=3) + '\n')
        return p

    def read(self):
        return json.loads(self.path.read_text())

    def command(self, verb, reason='Five reviewed', package_id='pkg'):
        argv = [sys.executable, '-B', str(SOURCE / 'ops.py'), verb, package_id]
        if reason is not None:
            argv += ['--reason', reason]
        return argv

    def run_op(self, verb, reason='Five reviewed'):
        return subprocess.run(self.command(verb, reason), env={**os.environ, 'CONVEYOR_ROOT': str(self.root)},
                              capture_output=True, text=True, timeout=10)

    def success(self, verb, state, settled=True):
        before = self.read()
        result = self.run_op(verb)
        self.assertEqual(result.returncode, 0, result.stderr)
        p = self.read()
        self.assertEqual(p['state'], state)
        self.assertEqual(len(p['events']), len(before.get('events', [])) + 1)
        ev = p['events'][-1]
        self.assertEqual(ev['event'], 'operator-' + verb)
        self.assertEqual(ev['evidence']['reason'], 'Five reviewed')
        self.assertEqual(ev['evidence']['actor'], 'five')
        self.assertEqual(json.loads((self.root / 'events.jsonl').read_text().splitlines()[-1]), ev)
        if settled:
            self.assertEqual(p['settled']['verb'], verb)
            self.assertEqual(p['settled']['reason'], 'Five reviewed')
            self.assertEqual(p['settled']['by'], 'five')
            self.assertIsInstance(p['settled']['at'], (int, float))
            self.assertNotIn('awaiting_five', p)
        return p

    def refusal(self, verb, reason='Five reviewed'):
        before = self.path.read_bytes()
        result = self.run_op(verb, reason)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(result.stderr)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse((self.root / 'events.jsonl').exists())


class OperatorTests(Scratch):
    def test_accept_parked_grade(self):
        artifact = self.root / 'artifact'
        artifact.write_bytes(b'parked fixture artifact')
        ssh = self.root / 'ssh'
        ssh.write_text('#!' + sys.executable + '\nimport sys\nexec(sys.stdin.read())\n')
        ssh.chmod(0o700)
        p = self.record(state='grading', awaiting_five=True, machine='handheld')
        conveyor.store_deliverable_manifest(p, str(self.root),
                                           {artifact.name: conveyor.hashlib.sha256(artifact.read_bytes()).hexdigest()})
        self.path.write_text(json.dumps(p))
        with patch.dict(os.environ, {'PATH': str(self.root), 'HOME': str(self.root)}):
            self.success('accept', 'accepted')

    def test_reject_parked_grade(self):
        artifact = self.root / 'artifact'
        artifact.write_bytes(b'parked fixture artifact')
        ssh = self.root / 'ssh'
        ssh.write_text('#!' + sys.executable + '\nimport sys\nexec(sys.stdin.read())\n')
        ssh.chmod(0o700)
        p = self.record(state='grading', awaiting_five=True, machine='handheld')
        conveyor.store_deliverable_manifest(p, str(self.root),
                                           {artifact.name: conveyor.hashlib.sha256(artifact.read_bytes()).hexdigest()})
        self.path.write_text(json.dumps(p))
        with patch.dict(os.environ, {'PATH': str(self.root), 'HOME': str(self.root)}):
            self.success('reject', 'rejected')

    def test_accept_and_reject_parked_build(self):
        for verb, state in [('accept', 'accepted'), ('reject', 'rejected')]:
            with self.subTest(verb=verb):
                artifact = self.root / 'artifact'
                artifact.write_bytes(b'parked fixture artifact')
                ssh = self.root / 'ssh'
                ssh.write_text('#!' + sys.executable + '\nimport sys\nexec(sys.stdin.read())\n')
                ssh.chmod(0o700)
                p = self.record(state='built', awaiting_five=True, machine='handheld')
                conveyor.store_deliverable_manifest(p, str(self.root),
                                                   {artifact.name: conveyor.hashlib.sha256(artifact.read_bytes()).hexdigest()})
                self.path.write_text(json.dumps(p))
                with patch.dict(os.environ, {'PATH': str(self.root), 'HOME': str(self.root)}):
                    self.success(verb, state)

    def test_cancel_queued_invalid_record(self):
        self.record(needs_five=True, awaiting_five=True)
        p = self.success('cancel', 'cancelled')
        self.assertNotIn('needs_five', p)

    def test_cancel_blocked_job_does_not_signal(self):
        self.record(state='blocked', work_orders={'build': {'job': {'job_id': 'old'}, 'state': 'blocked'}})
        self.success('cancel', 'cancelled')

    def test_unblock_preserves_fields_and_restores_work_orders(self):
        self.record(state='blocked', needs_five=True, blocked_reason='timeout', blocked_owner='five',
                    events=[{'event': 'needs-Five', 'state': 'blocked', 'previous_state': 'building'}],
                    work_orders={'build': {'job': {'job_id': 'old'}, 'state': 'blocked'},
                                 'grade': {'state': 'blocked'}})
        p = self.success('unblock', 'building', settled=False)
        self.assertNotIn('settled', p)
        for key, value in [('needs_five', True), ('blocked_reason', 'timeout'), ('blocked_owner', 'five')]:
            self.assertNotIn(key, p)
            self.assertEqual(p['events'][-1]['evidence'][key], value)
        self.assertEqual(p['work_orders']['build']['state'], 'running')
        self.assertNotIn('state', p['work_orders']['grade'])

    def test_unblock_previous_states_and_fallback(self):
        for previous in ['queued', 'briefed', 'building', 'built', 'grading', 'accepted', None]:
            with self.subTest(previous=previous):
                self.record(state='blocked', events=[{'event': 'needs-Five', 'state': 'blocked', 'previous_state': previous}])
                self.success('unblock', previous if previous in ('queued', 'briefed', 'building', 'built', 'grading') else 'queued', False)
        self.record(state='blocked')
        self.success('unblock', 'queued', False)

    def test_accept_reject_refuse_grade_in_flight(self):
        for verb in ('accept', 'reject'):
            self.record(state='grading', work_orders={'grade': {'state': 'running', 'job': {'job_id': 'live'}}})
            self.refusal(verb)

    def test_all_verbs_refuse_all_settled_states(self):
        for state in ('accepted', 'rejected', 'cancelled'):
            for verb in ('accept', 'reject', 'unblock', 'cancel'):
                with self.subTest(state=state, verb=verb):
                    self.record(state=state, awaiting_five=True)
                    self.refusal(verb)

    def test_unblock_requires_block(self):
        self.record()
        self.refusal('unblock')

    def test_cancel_refuses_any_running_job(self):
        for stage in ('build', 'grade'):
            self.record(work_orders={stage: {'job': {'job_id': 'live'}, 'state': 'running'}})
            self.refusal('cancel')

    def test_every_verb_requires_nonblank_reason(self):
        for verb in ('accept', 'reject', 'unblock', 'cancel'):
            for reason in (None, '', ' \t '):
                with self.subTest(verb=verb, reason=reason):
                    self.record(state='grading', awaiting_five=True)
                    self.refusal(verb, reason)

    def test_lock_covers_read_check_write(self):
        self.record(state='grading', awaiting_five=True)
        with open(self.root / 'drive.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            proc = subprocess.Popen(self.command('accept'), env={**os.environ, 'CONVEYOR_ROOT': str(self.root)},
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                with self.assertRaises(subprocess.TimeoutExpired):
                    proc.communicate(timeout=0.3)
                self.record(state='cancelled')
                before = self.path.read_bytes()
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)
            out, err = proc.communicate(timeout=10)
        self.assertNotEqual(proc.returncode, 0, out)
        self.assertIn('already settled', err)
        self.assertEqual(self.path.read_bytes(), before)


class EventTests(Scratch):
    def emit(self, p, state, name, **evidence):
        conveyor.event(p, state, name, **evidence)
        self.assertEqual(self.read(), p)

    def test_fifty_registrations_and_transition(self):
        p = self.record()
        with patch.object(conveyor.time, 'time', return_value=100):
            self.emit(p, 'queued', 'package-registered')
        with patch.object(conveyor.time, 'time', return_value=200):
            for _ in range(49):
                self.emit(p, 'queued', 'package-registered')
        self.assertEqual(len(p['events']), 1)
        self.assertEqual(p['events'][0]['repeat_count'], 50)
        self.assertEqual(p['events'][0]['last_repeat_at'], 200)
        self.assertEqual(p['events'][0]['ts'], 200)
        self.assertEqual(p['state_changed_at'], 100)
        self.assertEqual(len((self.root / 'events.jsonl').read_text().splitlines()), 1)
        self.emit(p, 'building', 'build-launched')
        self.assertEqual([ev['event_id'] for ev in p['events']], ['pkg:1', 'pkg:2'])
        self.assertEqual(len((self.root / 'events.jsonl').read_text().splitlines()), 2)

    def test_launch_key_components(self):
        p = self.record()
        def emit(stage='build', seat=1, attempt_id='a', extra=0):
            self.emit(p, 'queued', 'launch-intent', stage=stage,
                      configuration={'seat': seat, 'attempt_id': attempt_id, 'other': extra})
        emit()
        emit(extra=1)
        self.assertEqual(len(p['events']), 1)
        self.assertEqual(p['events'][-1]['repeat_count'], 2)
        emit(stage='grade')
        emit(stage='grade', seat=2)
        emit(stage='grade', seat=2, attempt_id='b')
        self.assertEqual(len(p['events']), 4)

    def test_transport_reason(self):
        p = self.record()
        for reason in ('offline', 'offline', 'timeout', 'offline'):
            self.emit(p, 'queued', 'transport-unknown', reason=reason)
        self.assertEqual(len(p['events']), 3)
        self.assertEqual([ev['repeat_count'] for ev in p['events']], [2, 1, 1])

    def test_name_and_state_must_match(self):
        p = self.record()
        self.emit(p, 'queued', 'package-registered')
        self.emit(p, 'briefed', 'package-registered')
        self.emit(p, 'briefed', 'transport-unknown', reason='offline')
        self.emit(p, 'briefed', 'package-registered')
        self.assertEqual(len(p['events']), 4)

    def test_other_events_never_fold(self):
        p = self.record()
        for _ in range(3):
            self.emit(p, 'queued', 'operator-unblock', reason='same')
        self.assertEqual(len(p['events']), 3)
        self.assertEqual([ev['repeat_count'] for ev in p['events']], [1, 1, 1])

    def test_old_format_folds_without_rewriting_earlier_history(self):
        old = {'event': 'package-registered', 'state': 'queued', 'previous_state': 'queued',
               'evidence': {}, 'ts': 1, 'event_id': 'pkg:2', 'package_id': 'pkg'}
        first = {**old, 'event_id': 'pkg:1', 'event': 'old-event'}
        self.record(events=[first, old], state_changed_at=1, last_event_id='pkg:2')
        p = self.read()
        self.emit(p, 'queued', 'package-registered')
        self.assertEqual(p['events'][0], first)
        self.assertNotIn('repeat_count', p['events'][0])
        self.assertEqual(p['events'][1]['repeat_count'], 2)
        self.assertEqual(p['state_changed_at'], 1)
        self.emit(p, 'built', 'build-finished')
        self.assertEqual(p['events'][-1]['event_id'], 'pkg:3')


class DriveTests(Scratch):
    def valid_record(self):
        work = {'brief_path': '/tmp/brief', 'brief_sha256': 'a' * 64,
                'dependencies': [], 'result_paths': ['result.txt'],
                'job': {'job_id': 'old', 'seat': 1, 'launched_at': 0},
                'attempts': [{'seat': 1}, {'seat': 2}], 'state': 'running',
                'last_growth_at': 0}
        return self.record(state='building', grade_follows=False, timeout_s=1,
                           work_dir='/tmp/work', effort='medium', machine='handheld',
                           seat_pool=[1, 2], model='gpt-6.2-sol', work_orders={'build': work})

    def test_unblock_validation_failure_reblocks_until_corrected(self):
        p = self.record()
        conveyor.block(p, 'missing fields')
        self.success('unblock', 'queued', False)
        p = self.read()
        conveyor.drive(p, set())
        self.assertEqual(p['state'], 'blocked')
        self.assertEqual(p['events'][-1]['event'], 'needs-Five')

    def test_unblock_reprobes_existing_job_and_reblocks_persistent_failures(self):
        for outcome, reason in [
                ('failed', 'terminal failure or ambiguous live launch; no automatic work retry'),
                ('ambiguous', 'terminal failure or ambiguous live launch; no automatic work retry'),
                ('dead', 'second dead launch'),
                ('running', 'timeout with unresolved evidence; never duplicate a job with results')]:
            with self.subTest(outcome=outcome):
                p = self.valid_record()
                p['work_orders']['build']['evidence'] = {'unit_state': 'inactive', 'tmux_alive': False}
                conveyor.block(p, reason)
                self.success('unblock', 'building', False)
                p = self.read()
                ev = {'unit_state': 'inactive', 'tmux_alive': False,
                      'files': {'result.txt': {'exists': False}},
                      'stage_result': {'exists': False}, 'deliverables': {}}
                if outcome in ('failed', 'ambiguous'):
                    w = p['work_orders']['build']
                    p['timeout_s'] = 10000
                    w.update(suspect_since=0, suspect_outcome=outcome,
                             suspect_progress=json.dumps({'activity': None, 'deliverables': {},
                                                          'stage_result': {'exists': False},
                                                          'result': {'exists': False}}, sort_keys=True))
                with patch.object(conveyor.time, 'time', return_value=700), \
                        patch.object(conveyor, 'remote', return_value=ev) as remote, \
                        patch.object(conveyor, 'observe', return_value=outcome):
                    conveyor.drive(p, set())
                remote.assert_called_once()
                self.assertEqual(remote.call_args.args[0]['op'], 'probe')
                self.assertEqual(remote.call_args.args[0]['job']['job_id'], 'old')
                self.assertEqual(p['state'], 'blocked')
                self.assertEqual(p['blocked_reason'], reason)
                self.assertEqual(len(p['work_orders']['build']['attempts']), 2)

    def test_settled_guard_is_byte_unchanged_before_validation(self):
        for state in ('accepted', 'rejected', 'cancelled'):
            self.record(state=state)
            before = self.path.read_bytes()
            p = self.read()
            original = copy.deepcopy(p)
            with patch.object(conveyor, 'validate', side_effect=AssertionError('must not validate')):
                conveyor.drive(p, set())
            self.assertEqual(p, original)
            self.assertEqual(self.path.read_bytes(), before)
            self.assertFalse((self.root / 'events.jsonl').exists())


if __name__ == '__main__':
    unittest.main()
