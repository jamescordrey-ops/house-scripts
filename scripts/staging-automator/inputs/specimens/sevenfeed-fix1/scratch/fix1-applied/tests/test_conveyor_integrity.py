"""Conveyor integrity: offline scratch and synthetic fixture regression coverage."""
import copy
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch
import conveyor
import lane_ctl
import ops
from tests.test_conveyor import Scratch
from tests.test_core_hardening import evidence, launch, record
import errno
import os
import hashlib as c_hashlib
import json as c_json
import os as c_os
from pathlib import Path as CPath
import subprocess as c_subprocess
import tempfile as c_tempfile
import unittest as c_unittest
from unittest.mock import patch as c_patch
import conveyor as c_driver
import lane_ctl as c_lane
from tests.test_core_hardening import record as c_record
import unittest


def fixture_manifest(record, directory, manifest):
    payload = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
    record.update(build_artifact_dir=str(directory), deliverable_manifest=manifest,
                  deliverable_manifest_sha256=hashlib.sha256(payload).hexdigest())


class DecisionEvidenceTests(Scratch):
    def test_copied_registration_reauthors_lifecycle_and_bindings(self):
        submission = record()
        declared = copy.deepcopy(submission['work_orders']['grade']['dependencies'])
        original_pin = conveyor.work_order_pin(submission)
        bound = {'path': 'artifact', 'sha256': 'd' * 64}
        submission.update(state='built', awaiting_five=True, blocked_reason='old', needs_five=True,
                          events=[{'event': 'old'}], settled={'verb': 'accept'},
                          deliverable_manifest={'artifact': 'd' * 64}, deliverable_manifest_sha256='e' * 64,
                          work_order_pin=original_pin)
        submission['work_orders']['grade']['dependencies'].append(bound)
        submission['work_orders']['grade']['bound_dependencies'] = [bound]
        for stage in submission['work_orders'].values():
            stage.update(state='running', job={'job_id': 'old'}, attempts=[{'job_id': 'old'}],
                         intent={'seat': 1}, evidence={'old': True}, folder_prepared=True)
        path = self.root / 'submission.json'
        path.write_text(json.dumps(submission))
        registration_source = Path(conveyor.__file__).with_name('register.py').read_text().replace(
            "root = Path('/srv/archive/windmill-stack/pilot/conveyor')",
            'root = Path(' + repr(str(self.root)) + ')')
        with patch.object(sys, 'argv', ['register.py', str(path)]), patch('builtins.print'):
            exec(compile(registration_source, 'register.py', 'exec'), {})
        stored = self.read()
        self.assertEqual(stored['state'], 'queued')
        for field in ('awaiting_five', 'needs_five', 'blocked_reason', 'events', 'settled',
                      'deliverable_manifest', 'deliverable_manifest_sha256'):
            self.assertNotIn(field, stored)
        for stage in stored['work_orders'].values():
            for field in ('state', 'job', 'attempts', 'intent', 'evidence',
                          'bound_dependencies', 'folder_prepared'):
                self.assertNotIn(field, stage)
        self.assertEqual(stored['work_orders']['grade']['dependencies'], declared)
        self.assertEqual(conveyor.work_order_pin(stored), stored['work_order_pin'])
        self.assertNotEqual(stored['work_order_pin'], original_pin)  # Fresh default grade folder.

    def test_settlement_refuses_absent_missing_and_changed_manifest_evidence(self):
        for verb in ('accept', 'reject'):
            for fault, reason in (('absent', 'manifest .* missing'),
                                  ('missing', 'missing'), ('changed', 'changed')):
                for state in ('built', 'grading'):
                    with self.subTest(verb=verb, fault=fault, state=state):
                        p = self.record(state=state, awaiting_five=True, machine='handheld')
                        artifact = self.root / 'artifact.txt'
                        artifact.write_bytes(b'original reviewed fixture')
                        if fault != 'absent':
                            manifest = {'artifact.txt': hashlib.sha256(artifact.read_bytes()).hexdigest()}
                            fixture_manifest(p, self.root, manifest)
                        self.path.write_text(json.dumps(p))
                        if fault == 'missing':
                            artifact.unlink()
                        if fault == 'changed':
                            artifact.write_bytes(b'changed after parking')
                        before = self.path.read_bytes()
                        with patch.object(conveyor, 'remote', side_effect=lambda cfg:
                                          lane_ctl.action(cfg, self.root, self.root)):
                            with self.assertRaisesRegex(ValueError, reason):
                                ops.operate(verb, 'pkg', 'fixture review', self.root)
                        self.assertEqual(self.path.read_bytes(), before)
                        self.assertFalse((self.root / 'events.jsonl').exists())

    def test_cancel_refuses_uncertain_launch_and_running_without_job(self):
        for progress, reason in (({'intent': {'seat': 1}}, 'unresolved launch intent'),
                                 ({'state': 'running'}, 'work order in flight')):
            with self.subTest(progress=progress):
                self.record(state='building', work_orders={'build': progress})
                self.refusal('cancel')
                self.assertIn(reason, self.run_op('cancel').stderr)

    def test_completion_requires_fresh_carrier_and_each_declared_artifact(self):
        for target in ('marker', 'artifact'):
            for fault in ('missing timestamp', 'before launch'):
                with self.subTest(target=target, fault=fault):
                    p = record()
                    build = p['work_orders']['build']
                    cfg = conveyor.configuration(p, 'build', 1)
                    cfg['attempt_id'] = 'pkg-build-1'
                    job = launch(cfg, 100)
                    build.update(job=job, attempts=[job], state='running')
                    p['state'] = 'building'
                    ev = evidence(True)
                    ev['stage_result'] = {'exists': False}
                    receipt = (ev['files']['result.txt'] if target == 'marker'
                               else ev['deliverables']['artifact'])
                    if fault == 'missing timestamp':
                        del receipt['mtime']
                    else:
                        receipt['mtime'] = 99
                    with patch.object(conveyor, 'remote', return_value=ev), \
                            patch.object(conveyor.time, 'time', return_value=100):
                        conveyor.drive(p, set())
                    with patch.object(conveyor, 'remote', return_value=ev), \
                            patch.object(conveyor.time, 'time', return_value=146):
                        conveyor.drive(p, set())
                    self.assertEqual(p['state'], 'blocked')
                    self.assertIn('stale result evidence', p['blocked_reason'])
                    self.assertNotIn('deliverable_manifest', p)
                    self.assertNotIn('bound_dependencies', p['work_orders']['grade'])
                    self.assertFalse(p.get('awaiting_five', False))

    def test_real_probe_cannot_bind_artifact_left_by_previous_run(self):
        import os
        import subprocess

        p = record()
        work = self.root / 'reused-work'
        work.mkdir()
        jobdir = self.root / 'this-run'
        jobdir.mkdir()
        p.update(work_dir=str(work), state='building')
        build = p['work_orders']['build']
        cfg = conveyor.configuration(p, 'build', 1)
        cfg['attempt_id'] = 'pkg-build-1'
        job = launch(cfg, 100)
        job['job_dir'] = str(jobdir)
        build.update(job=job, attempts=[job], state='running')
        for path, stamp in ((jobdir / 'result.txt', 101), (work / 'RESULTS.md', 101),
                            (work / 'artifact', 90)):
            path.write_text('disposable fixture artifact')
            os.utime(path, (stamp, stamp))
        with patch.object(conveyor, 'remote', side_effect=lambda cfg:
                          lane_ctl.action(cfg, self.root, self.root)), \
                patch.object(lane_ctl, 'run',
                             return_value=subprocess.CompletedProcess([], 0, 'inactive', '')):
            for tick in (101, 147):
                with patch.object(conveyor.time, 'time', return_value=tick):
                    conveyor.drive(p, set())
        self.assertEqual(p['state'], 'blocked')
        self.assertIn('stale result evidence', p['blocked_reason'])
        self.assertEqual(build['evidence']['files']['result.txt']['mtime'], 101)
        self.assertEqual(build['evidence']['deliverables']['artifact']['mtime'], 90)
        self.assertNotIn('bound_dependencies', p['work_orders']['grade'])
        self.assertNotIn('deliverable_manifest', p)


class StoreIntegrityTests(Scratch):
    def setUp(self):
        super().setUp()
        rollout = patch.object(conveyor, 'CHIEF_ROLLOUT_PROFILE', None)
        rollout.start()
        self.addCleanup(rollout.stop)
        self.live_snapshot = self.root / 'state-latest.json'
        self.shadow_snapshot = self.root / 'conveyor-latest.json'
        real_atomic = conveyor.atomic

        def scratch_atomic(path, value):
            if path == Path('/shadow/conveyor-latest.json'):
                path = self.shadow_snapshot
            self.assertTrue(path.is_relative_to(self.root), path)
            return real_atomic(path, value)

        self.addCleanup(os.umask, os.umask(0))
        patcher = patch.object(conveyor, 'atomic', side_effect=scratch_atomic)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_bad_records_do_not_block_the_healthy_package_or_either_snapshot(self):
        self.record(machine='handheld')
        root = self.root / 'packages'
        malformed = root / 'bad.json'
        malformed.write_text('{"payload": "private fixture",\n  "partial":')
        malformed_original = malformed.read_bytes()
        unreadable = root / 'denied.json'
        unreadable.write_text('{}')
        (root / 'wrong.json').write_text('{"package_id":"wrong","work_orders":[]}')
        (root / 'events.json').write_text('{"package_id":"events","events":[null]}')
        real_read = Path.read_text

        def read(path, *args, **kwargs):
            if path == unreadable:
                raise OSError(errno.EACCES, 'sensitive I/O detail', '/private/read/location')
            return real_read(path, *args, **kwargs)

        def drive(package, _reserved):
            package['state'] = 'building'

        with patch.object(Path, 'read_text', read), patch.object(conveyor, 'drive', side_effect=drive) as run:
            result = conveyor.cycle()
        run.assert_called_once()
        self.assertEqual(self.read()['state'], 'building')
        self.assertEqual(result['packages'], {'pkg': 'building'})
        errors = result['package_errors']
        self.assertRegex(errors['bad.json'], r'invalid JSON at line \d+ column \d+')
        self.assertEqual(errors['denied.json'], 'record I/O error (errno 13)')
        self.assertEqual(errors['wrong.json'], 'invalid package state fields')
        self.assertEqual(errors['events.json'], 'invalid latest package event')
        self.assertEqual(malformed.read_bytes(), malformed_original)
        self.assertEqual(unreadable.read_text(), '{}')

        for path in (self.live_snapshot, self.shadow_snapshot):
            body = path.read_text()
            snapshot = json.loads(body)
            self.assertEqual(snapshot['packages']['pkg']['state'], 'building')
            self.assertEqual(snapshot['package_errors'], errors)
            self.assertNotIn('private fixture', body)
            self.assertNotIn('sensitive I/O detail', body)
            self.assertNotIn('/private/read/location', body)

        for path in (malformed, unreadable, root / 'wrong.json', root / 'events.json'):
            path.unlink()
        with patch.object(conveyor, 'drive', side_effect=drive):
            next_cycle = conveyor.cycle()
        self.assertNotIn('package_errors', next_cycle)
        for path in (self.live_snapshot, self.shadow_snapshot):
            self.assertNotIn('package_errors', json.loads(path.read_text()))

    def test_receipt_without_job_directory_id_is_still_visible_and_reserves(self):
        self.record(machine='handheld', state='building', work_orders={'build': {
            'state': 'running', 'job': {'seat': 2, 'job_id': None, 'launched_at': 12},
        }})
        with patch.object(conveyor, 'drive') as run:
            result = conveyor.cycle()
        self.assertEqual(result['packages'], {'pkg': 'building'})
        self.assertEqual(run.call_args.args[1], {('handheld', 2)})
        for path in (self.live_snapshot, self.shadow_snapshot):
            lane, = json.loads(path.read_text())['lanes']
            self.assertIsNone(lane['job_id'])
            self.assertEqual(lane['seat'], 2)

    def test_interrupted_suffix_write_keeps_authoritative_history(self):
        history = self.root / 'history.jsonl'
        lines = [b'{"ts":1,"lanes":{}}\n', b'{ "ts":2, "lanes":{} }\n',
                 b'{"ts":3,"lanes":{}}\n', b'{"ts":4,"lanes":{}}\n']
        old = b''.join(lines)
        history.write_bytes(old)
        real_temporary = conveyor.tempfile.NamedTemporaryFile

        class InterruptedFile:
            def __init__(self, *args, **kwargs):
                self.file = real_temporary(*args, **kwargs)
                self.name = self.file.name

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return self.file.__exit__(*exc)

            def fileno(self):
                return self.file.fileno()

            def writelines(self, suffix):
                self.file.write(suffix[0][:6])
                self.file.flush()
                raise OSError(errno.ENOSPC, 'injected partial temp write')

        with patch.object(conveyor, 'HISTORY_MAX_BYTES', 1):
            with patch.object(conveyor.tempfile, 'NamedTemporaryFile', side_effect=InterruptedFile):
                with patch.object(conveyor.time, 'time', return_value=5):
                    conveyor.cycle()
            self.assertEqual(history.read_bytes(), old + b'{"ts": 5, "lanes": {}}\n')
            self.assertEqual(list(self.root.glob('.history-*.tmp')), [])
            with patch.object(conveyor.time, 'time', return_value=6):
                conveyor.cycle()
        self.assertEqual(history.read_bytes(), lines[3] + b'{"ts": 5, "lanes": {}}\n{"ts": 6, "lanes": {}}\n')


class ProbePrivacyTests(c_unittest.TestCase):
    def setUp(self):
        temp = c_tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = CPath(temp.name)
        self.work = self.root / 'work'
        self.job = self.root / 'job'
        self.work.mkdir()
        self.job.mkdir()

    def test_native_probe_sanitizes_every_carrier_before_returning_evidence(self):
        secret = 'synthetic-only-never-persist'
        staged = self.work / '.codex-rc-fake'
        staged.mkdir()
        files = {
            self.job / 'status.txt': 'Authorization: Bearer ' + secret,
            self.job / 'result.txt': '  BLOCKED: https://demo:' + secret + '@example.invalid/file',
            self.job / 'transcript.txt': '"apiKey": "' + secret + '"',
            staged / 'result.txt': 'DONE https://example.invalid/#access%5Ftoken%3D' + secret,
            self.work / 'artifact': 'DONE ' + 'é' * 700,
            self.work / 'padded': ' ' * 275 + 'BLOCKED: fixture',
            self.work / 'oversize': 'DONE ' + 'z' * 6000 + ' key=' + secret,
        }
        for path, content in files.items():
            path.write_text(content + '\nsecond line must never be evidence', encoding='utf-8')
        cfg = {'op': 'probe', 'machine': 'handheld', 'seat': 1, 'work_dir': str(self.work),
               'result_paths': ['artifact', 'padded', 'oversize'],
               'job': {'job_id': 'fake', 'job_dir': str(self.job), 'unit': 'fake', 'launched_at': 0}}
        with c_patch.object(c_lane, 'run', return_value=c_subprocess.CompletedProcess([], 0, 'inactive', '')):
            ev = c_lane.action(cfg, self.root, self.root)
        self.assertNotIn(secret, c_json.dumps(ev))
        self.assertNotIn('second line', c_json.dumps(ev))
        self.assertEqual(ev['files']['status.txt']['first_line'], '[redacted]')
        self.assertEqual(ev['files']['result.txt']['first_line'], 'BLOCKED [redacted]')
        self.assertEqual(ev['files']['transcript.txt']['first_line'], '[redacted]')
        self.assertEqual(ev['stage_result']['first_line'], 'DONE [redacted]')
        capped = ev['deliverables']['artifact']['first_line']
        self.assertTrue(capped.startswith('DONE '))
        self.assertGreaterEqual(len(capped.encode()), 255)
        self.assertLessEqual(len(capped.encode()), 256)
        self.assertEqual(ev['deliverables']['padded']['first_line'], 'BLOCKED [truncated]')
        self.assertEqual(ev['deliverables']['oversize']['first_line'], 'DONE [truncated]')

        # All values are synthetic. Cover compound names in assignments and
        # flags, a decoded URL parameter, and ordinary words with "key" inside.
        first_line = self.work / 'synthetic-first-line'
        for line, expected in (
            ('SECRET_KEY={}', '[redacted]'),
            ('export AWS_SECRET_KEY={}', '[redacted]'),
            ('aws_secret_key={}', '[redacted]'),
            ('secret_key: {}', '[redacted]'),
            ('secretKey: {}', '[redacted]'),
            ('{{"api_key_id": "{}"}}', '[redacted]'),
            ('password1={}', '[redacted]'),
            ('password_hash={}', '[redacted]'),
            ('export GITHUB_TOKEN_RW={}', '[redacted]'),
            ('PRIVATE_KEY_PEM={}', '[redacted]'),
            ('run --secret-key {}', '[redacted]'),
            ('DONE ran deploy --secret-key {}', 'DONE [redacted]'),
            ('BLOCKED ran deploy --secret-key={}', 'BLOCKED [redacted]'),
            ('DONE https://example.invalid/#session%5Fid%5Fbackup%3D{}', 'DONE [redacted]'),
            ('pwd={}', '[redacted]'),
            ('DONE monkey=active keyboard: connected', 'DONE monkey=active keyboard: connected'),
            ('DONE updated --keyboard-layout us', 'DONE updated --keyboard-layout us'),
        ):
            with self.subTest(line=line):
                first_line.write_text(line.format(secret) + '\n', encoding='utf-8')
                self.assertEqual(c_lane.probe_first_line(first_line), expected)

    def test_external_probe_redaction_survives_record_event_and_both_snapshots(self):
        secret = 'synthetic-value-for-redaction-regression'
        brief = self.work / 'build.md'
        brief.write_text('synthetic brief')
        (self.job / 'result.txt').write_text('BLOCKED password=' + secret)
        (self.job / 'status.txt').write_text('status fixture')
        (self.job / 'transcript.txt').write_text('user@example.invalid must not be evidence')
        (self.work / 'RESULTS.md').write_text('DONE ' + 'z' * 800)
        (self.work / 'artifact').write_text('other fixture output')
        p = c_record(grade=False)
        p.update(driver='external', family='claude', model='opus', work_dir=str(self.work))
        p['work_orders']['build'].update(brief_path=str(brief),
            brief_sha256=c_hashlib.sha256(brief.read_bytes()).hexdigest(), dependencies=[],
            job_root=str(self.job), job_started_at=1)
        packages = self.root / 'packages'
        packages.mkdir()
        path = packages / 'pkg.json'
        path.write_text(c_json.dumps(p))
        actual_atomic = c_driver.atomic
        shadow = self.root / 'shadow.json'

        def local_atomic(destination, obj):
            return actual_atomic(shadow if str(destination).startswith('/shadow/') else destination, obj)

        def local_read_only(cfg):
            if cfg['op'] == 'chief-stream-read':
                self.assertEqual(cfg['bounded'], True)
                self.assertEqual(cfg['page'], 0)
                return {'snapshot': {
                    'state': {'last_reading': 0, 'attributed': 0, 'running': []},
                    'state_mark': [0, 0, 'a' * 64], 'launches_mark': [0, 0, 'b' * 64],
                    'launches': [], 'reports': [],
                }}
            self.assertEqual(cfg['op'], 'external-probe')
            return c_lane.action(cfg, self.root, self.root)

        saved_umask = c_os.umask(0o007)
        try:
            with (c_patch.object(c_driver, 'ROOT', self.root),
                  c_patch.object(c_driver, 'CHIEF_ROLLOUT_PROFILE', None),
                  c_patch.object(c_driver, 'atomic', side_effect=local_atomic),
                  c_patch.object(c_driver, 'remote', side_effect=local_read_only),
                  c_patch.object(c_lane, 'run', side_effect=AssertionError('no subprocess'))):
                c_driver.cycle()
        finally:
            c_os.umask(saved_umask)
        updated = c_json.loads(path.read_text())
        self.assertEqual(updated['blocked_reason'], 'BLOCKED [redacted]')
        self.assertEqual(updated['events'][-1]['evidence']['reason'], 'BLOCKED [redacted]')
        ev = updated['work_orders']['build']['evidence']
        self.assertTrue(ev['deliverables']['RESULTS.md']['first_line'].startswith('DONE'))
        self.assertEqual(len(ev['deliverables']['RESULTS.md']['first_line'].encode()), 256)
        for record_path in (path, self.root / 'events.jsonl', self.root / 'state-latest.json', shadow):
            with self.subTest(record_path=record_path):
                raw = record_path.read_text()
                self.assertNotIn(secret, raw)
                self.assertNotIn('user@example.invalid', raw)

    def test_legacy_remote_rehash_checks_live_bytes_without_creating_sidecar(self):
        artifact = self.work / 'artifact'
        artifact.write_bytes(b'synthetic original bytes')
        manifest = {'artifact': c_hashlib.sha256(artifact.read_bytes()).hexdigest()}
        pin = c_hashlib.sha256(c_json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        cfg = {'op': 'rehash-grade', 'machine': 'handheld', 'work_dir': str(self.work),
               'manifest': manifest, 'manifest_sha256': pin}
        with c_patch.object(c_lane, 'run', side_effect=AssertionError('no subprocess')):
            matching = c_lane.action(cfg, self.root, self.root)
            artifact.write_bytes(b'synthetic changed bytes')
            changed = c_lane.action(cfg, self.root, self.root)
            artifact.unlink()
            missing = c_lane.action(cfg, self.root, self.root)
        self.assertTrue(matching['ok'])
        self.assertEqual(matching['outcome'], 'match')
        self.assertEqual(matching['checks'][0]['sha256'], manifest['artifact'])
        self.assertFalse(changed['ok'])
        self.assertEqual(changed['outcome'], 'mismatch')
        self.assertTrue(changed['checks'][0]['exists'])
        self.assertNotEqual(changed['checks'][0]['sha256'], manifest['artifact'])
        self.assertFalse(missing['ok'])
        self.assertEqual(missing['outcome'], 'mismatch')
        self.assertFalse(missing['checks'][0]['exists'])
        self.assertEqual(list(self.work.iterdir()), [])

    def test_first_launch_refuses_old_deliverables_before_local_driver_start(self):
        brief = self.work / 'build.md'
        brief.write_text('synthetic brief')
        (self.work / 'artifact').write_bytes(b'yesterday')
        c_os.utime(self.work / 'artifact', (1, 1))
        cfg = {'op': 'launch', 'machine': 'handheld', 'seat': 1,
               'attempt_id': 'fixture', 'work_dir': str(self.work), 'result_paths': ['artifact'],
               'brief_path': str(brief), 'brief_sha256': c_hashlib.sha256(brief.read_bytes()).hexdigest(),
               'dependencies': [], 'prior_jobs': []}
        with (c_patch.object(c_lane, 'run', side_effect=AssertionError('no shell')),
              c_patch.object(c_lane.subprocess, 'run', side_effect=AssertionError('no launch'))):
            result = c_lane.action(cfg, self.root, self.root)
        self.assertFalse(result['ok'])
        self.assertEqual(result['error_class'], 'result-present')
        self.assertFalse((self.root / 'fixture.json').exists())


class LegacyReviewAuthorizationTests(Scratch):
    def test_default_decision_refuses_but_explicit_review_records_basis(self):
        for verb, final in (('accept', 'accepted'), ('reject', 'rejected')):
            with self.subTest(verb=verb):
                self.record(state='built', awaiting_five=True)
                before = self.path.read_bytes()
                with self.assertRaisesRegex(ValueError, 'manifest'):
                    ops.operate(verb, 'pkg', 'reviewed', self.root)
                self.assertEqual(before, self.path.read_bytes())
                ops.operate(verb, 'pkg', 'manual artifact review', self.root,
                            operator_review_no_manifest=True)
                result = self.read()
                event = result['events'][-1]
                settled = result['settled']
                self.assertEqual(final, result['state'])
                self.assertEqual('operator-' + verb, event['event'])
                self.assertEqual(verb, settled['verb'])
                self.assertEqual('manual artifact review', settled['reason'])
                self.assertEqual('manual artifact review', event['evidence']['reason'])
                self.assertEqual('operator-review-no-manifest', settled['settlement_basis'])
                self.assertEqual('operator-review-no-manifest', event['evidence']['settlement_basis'])
                self.assertIn(event, [json.loads(line) for line in
                                      (self.root / 'events.jsonl').read_text().splitlines()])

    def test_review_flag_is_never_a_manifest_verification_override(self):
        for shape in ('missing', 'changed', 'bad-digest', 'only-digest', 'null-manifest'):
            with self.subTest(shape=shape):
                p = self.record(state='grading', awaiting_five=True, machine='handheld')
                artifact = self.root / 'result.md'
                artifact.write_bytes(b'original bytes')
                manifest = {'result.md': hashlib.sha256(artifact.read_bytes()).hexdigest()}
                fixture_manifest(p, self.root, manifest)
                if shape == 'missing':
                    artifact.unlink()
                elif shape == 'changed':
                    artifact.write_bytes(b'different bytes')
                elif shape == 'bad-digest':
                    p['deliverable_manifest_sha256'] = '0' * 64
                elif shape == 'only-digest':
                    del p['deliverable_manifest']
                else:
                    p['deliverable_manifest'] = None
                self.path.write_text(json.dumps(p))
                before = self.path.read_bytes()
                with self.assertRaisesRegex(ValueError, 'manifest'):
                    ops.operate('accept', 'pkg', 'reviewed', self.root,
                                operator_review_no_manifest=True)
                self.assertEqual(before, self.path.read_bytes())
                self.assertFalse((self.root / 'events.jsonl').exists())


class FolderlessRehashIntegrationTests(Scratch):
    def exercise(self, mutate):
        work = self.root / 'work'
        work.mkdir()
        p = record()
        p['work_dir'] = str(work)
        for name in p['work_orders']['build']['result_paths']:
            (work / name).write_text('original ' + name)
        original_pin = p['work_order_pin'] = conveyor.work_order_pin(p)
        calls = []
        current = 100

        def transport(cfg):
            op = cfg['op']
            calls.append(op)
            if op == 'launch':
                return launch(cfg, current)
            if op == 'rehash-grade':
                self.assertNotIn('grade_context', cfg)
                self.assertEqual(str(work), cfg['work_dir'])
                with patch.object(lane_ctl, 'run', side_effect=AssertionError('external process')):
                    return lane_ctl.action(cfg, self.root, self.root)
            self.assertEqual('probe', op)
            ev = evidence(True)
            ev['files']['result.txt']['mtime'] = current
            ev['stage_result']['mtime'] = current
            ev['deliverables'] = {}
            for name in cfg['result_paths']:
                path = work / name
                ev['deliverables'][name] = dict(lane_ctl.digest(path),
                                                first_line=path.read_text().splitlines()[0])
            return ev

        def tick(when):
            nonlocal current
            current = when
            with patch.object(conveyor.time, 'time', return_value=current):
                conveyor.drive(p, set())

        with patch.object(conveyor, 'remote', side_effect=self.with_brief(transport)):
            for stamp in (100, 101, 147):
                tick(stamp)
            self.assertEqual('built', p['state'])
            manifest = {n: hashlib.sha256((work / n).read_bytes()).hexdigest()
                        for n in p['work_orders']['build']['result_paths']}
            self.assertEqual(manifest, p['deliverable_manifest'])
            self.assertEqual(original_pin, conveyor.work_order_pin(p))
            tick(148)
            self.assertEqual('grading', p['state'])
            if mutate:
                (work / 'artifact').write_bytes(b'modified during grade')
            (work / 'GRADE.md').write_text('ACCEPT fixture grade')
            for stamp in (149, 195):
                tick(stamp)
        self.assertEqual('rehash-grade', calls[-1])
        self.assertNotIn('grade_folder', p)
        self.assertEqual(original_pin, conveyor.work_order_pin(p))
        self.assertEqual(manifest, p['deliverable_manifest'])
        self.assertFalse((work / '.conveyor-deliverables.json').exists())
        return p

    def test_folderless_grade_rehash_matches_original_artifacts(self):
        p = self.exercise(mutate=False)
        self.assertTrue(p['awaiting_five'])
        self.assertEqual('match', p['deliverable_rehash']['outcome'])
        self.assertTrue(p['work_orders']['grade']['verdict_accepted'])

    def test_folderless_grade_artifact_change_voids_grade(self):
        p = self.exercise(mutate=True)
        self.assertEqual('blocked', p['state'])
        self.assertFalse(p.get('awaiting_five', False))
        self.assertEqual('mismatch', p['deliverable_rehash']['outcome'])
        self.assertFalse(p['work_orders']['grade']['verdict_accepted'])
        self.assertIn('grade void', p['blocked_reason'])
