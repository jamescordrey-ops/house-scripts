"""C6 self-checks: real probe metadata from scratch job roots; no live transport."""
import copy
import hashlib
import json
import shutil
from pathlib import Path
import subprocess
from unittest.mock import patch

import conveyor as c
import lane_ctl as lane
from tests.test_conveyor import Scratch


class ReconciliationTests(Scratch):
    def setUp(self):
        super().setUp()
        self.home = self.root / 'home'
        self.work = self.root / 'work'
        self.jobdir = self.root / 'job'
        for path in (self.home, self.work, self.jobdir):
            path.mkdir()
        (self.work / 'build.md').write_text('Fixture build brief\n')
        (self.work / 'grade.md').write_text('Fixture grade brief\n')
        (self.jobdir / 'transcript.txt').write_text('Stopped job\n')
        (self.jobdir / 'status.txt').write_text('complete rc=1\n')
        self.unit, self.tmux = 'inactive', False
        self.now = 100
        self.calls = []
        self.transport_guard = patch.object(c, 'run_program', side_effect=AssertionError('network forbidden'))
        self.transport_guard.start()
        self.addCleanup(self.transport_guard.stop)

    def package(self, grade=False, folder=False, stage='build', pinned=False):
        def order(name):
            brief = self.work / (name + '.md')
            return {'brief_path': str(brief),
                    'brief_sha256': hashlib.sha256(brief.read_bytes()).hexdigest(),
                    'dependencies': [], 'result_paths': ['RESULTS.md', 'artifact']}
        p = self.record(state='building' if stage == 'build' else 'grading',
                        driver='windmill', machine='handheld', work_dir=str(self.work),
                        model='gpt-6.2-sol', effort='medium', timeout_s=200,
                        grade_follows=grade or stage == 'grade', seat_pool=[1, 2, 3],
                        work_orders={'build': order('build')})
        if p['grade_follows']:
            p['work_orders']['grade'] = order('grade')
        if folder:
            p['grade_folder'] = str(self.root / 'grade')
        job = {'ok': True, 'job_id': 'fixture', 'seat': 1, 'launched_at': 0,
               'job_dir': str(self.jobdir), 'unit': 'fixture.service',
               'lane_key': 'handheld/codex/seat1', 'checks': []}
        p['work_orders'][stage].update(job=job, attempts=[copy.deepcopy(job)], state='running')
        if pinned:
            p['work_order_pin'] = c.work_order_pin(p)
        return p

    def fake_run(self, argv):
        if argv[0] == 'systemctl':
            return subprocess.CompletedProcess(argv, 0, self.unit, '')
        if argv[:2] == ['tmux', 'has-session']:
            return subprocess.CompletedProcess(argv, 0 if self.tmux else 1, '', '')
        raise AssertionError('unexpected process: ' + repr(argv))

    def fixture(self, cfg):
        self.calls.append(copy.deepcopy(cfg))
        if cfg['op'] not in ('probe', 'prepare-grade', 'rehash-grade'):
            raise AssertionError('unexpected launch: ' + cfg['op'])
        with patch.object(lane, 'run', side_effect=self.fake_run):
            return lane.action(cfg, self.home, self.root)

    def drive(self, p, now):
        self.now = now
        with patch.object(c.time, 'time', return_value=now), patch.object(c, 'remote', side_effect=self.fixture):
            c.drive(p, set())

    def partial(self, line='Ordinary results'):
        (self.work / 'RESULTS.md').write_text(line + '\nDetails\n')

    def assert_one_attempt(self, p, stage='build'):
        w = p['work_orders'][stage]
        self.assertEqual(len(w['attempts']), 1)
        self.assertFalse(w.get('dead_attempts'))
        self.assertTrue(all(x['op'] != 'launch' for x in self.calls))

    def test_blocked_partial_deliverable_after_timeout(self):
        for grade in (False, True):
            with self.subTest(grade=grade):
                p = self.package(grade=grade, pinned=True)
                self.partial('  BLOCKED: fixture credentials absent  ')
                self.drive(p, 100)
                self.drive(p, 200)
                self.assertEqual(p['state'], 'building')
                self.drive(p, 201)
                self.assertEqual(p['blocked_reason'], 'BLOCKED: fixture credentials absent')
                self.assertEqual(p['work_orders']['build']['state'], 'blocked')
                self.assertFalse(p.get('awaiting_five'))
                self.assert_one_attempt(p)
                self.drive(p, 202)
                self.assertEqual(len(p['events']), 1)

    def test_partial_build_finishes_with_missing_deliverable_evidence(self):
        p = self.package(pinned=True)
        self.partial()
        (self.jobdir / 'result.txt').write_text('Builder stopped\n')
        self.drive(p, 100)
        self.drive(p, 201)
        self.assertEqual(p['state'], 'built')
        self.assertTrue(p['awaiting_five'])
        self.assertEqual(p['work_orders']['build']['state'], 'finished-unverified')
        self.assertFalse(p['events'][-1]['evidence']['artifacts']['artifact']['exists'])
        self.assertEqual(p['events'][-1]['event'], 'build-finished')
        self.assertEqual(c.work_order_pin(p), p['work_order_pin'])
        self.drive(p, 1000)
        self.assert_one_attempt(p)

    def test_missing_build_artifact_rejected_by_grade_preparation(self):
        p = self.package(grade=True, folder=True, pinned=True)
        self.partial()
        self.drive(p, 100)
        self.drive(p, 201)
        self.assertEqual([e['event'] for e in p['events']], ['build-finished', 'needs-Five'])
        self.assertEqual(p['deliverable_manifest']['artifact'], '')
        self.assertIn('grade folder preparation failed:', p['blocked_reason'])
        self.assertIn('artifact', p['blocked_reason'])
        self.assertEqual(c.work_order_pin(p), p['work_order_pin'])
        self.assert_one_attempt(p)

    def test_missing_artifact_legacy_grade_dependency_check(self):
        p = self.package(grade=True, pinned=True)
        self.partial()
        self.drive(p, 100)
        self.drive(p, 201)
        self.assertEqual(p['state'], 'built')
        self.drive(p, 202)
        self.assertEqual(p['blocked_reason'], 'expected sha256 required')
        self.assert_one_attempt(p)

    def test_live_units_and_tmux_do_not_reconcile_even_after_old_grace(self):
        for unit, tmux in [('active', False), ('activating', False), ('deactivating', False), ('failed', True)]:
            with self.subTest(unit=unit, tmux=tmux):
                self.unit, self.tmux = unit, tmux
                (self.jobdir / 'tmux-session.txt').write_text('fixture-session')
                p = self.package()
                self.partial('BLOCKED: still live')
                self.drive(p, 100)
                self.drive(p, 201)
                self.drive(p, 1000)
                self.assertEqual(p['state'], 'building')
                self.assertEqual(p.get('events', []), [])
                self.assert_one_attempt(p)

    def test_stage_timeout_override_and_exact_deadline(self):
        p = self.package()
        p['work_orders']['build']['timeout_s'] = 500
        self.partial()
        for now in (100, 201, 499, 500):
            self.drive(p, now)
            self.assertEqual(p['state'], 'building')
        self.drive(p, 501)
        self.assertEqual(p['state'], 'built')
        self.assert_one_attempt(p)

    def test_activity_growth_requires_full_quiet_bound(self):
        p = self.package()
        self.partial()
        self.drive(p, 100)
        (self.jobdir / 'transcript.txt').write_text('New transcript activity\n')
        self.drive(p, 1000)
        self.drive(p, 1044)
        self.assertEqual(p['state'], 'building')
        self.drive(p, 1045)
        self.assertEqual(p['state'], 'built')
        self.assert_one_attempt(p)

    def test_suspect_with_results_resolves_before_suspect_window_expires(self):
        p = self.package()
        self.partial()
        self.drive(p, 100)
        self.drive(p, 145)
        w = p['work_orders']['build']
        self.assertEqual(w['suspect_since'], 145)
        # Re-load the persisted shape as a restarted drive would.
        p = json.loads(json.dumps(p))
        self.drive(p, 201)
        self.assertEqual(p['state'], 'built')
        self.assertFalse(any(k.startswith('suspect_') for k in p['work_orders']['build']))
        self.assert_one_attempt(p)

    def test_seen_then_removed_results_never_retry(self):
        p = self.package()
        self.partial()
        self.drive(p, 100)
        (self.work / 'RESULTS.md').unlink()
        (self.jobdir / 'status.txt').unlink()
        self.drive(p, 201)
        self.assertEqual(p['state'], 'built')
        self.drive(p, 1000)
        self.assert_one_attempt(p)

    def test_job_or_staged_result_alone_can_finish(self):
        for staged in (False, True):
            with self.subTest(staged=staged):
                p = self.package()
                path = (self.work / '.codex-rc-fixture' / 'result.txt') if staged else self.jobdir / 'result.txt'
                path.parent.mkdir(exist_ok=True)
                path.write_text('Stopped without deliverables\n')
                self.drive(p, 100)
                self.drive(p, 201)
                self.assertEqual(p['state'], 'built')
                self.assertTrue(p['awaiting_five'])
                self.assert_one_attempt(p)
                path.unlink()

    def test_incomplete_grade_awaits_five(self):
        p = self.package(stage='grade')
        self.partial()
        self.drive(p, 100)
        self.drive(p, 201)
        self.assertEqual(p['state'], 'grading')
        self.assertTrue(p['awaiting_five'])
        self.assertEqual(p['work_orders']['grade']['state'], 'finished-unverified')
        self.assertEqual(p['events'][-1]['event'], 'grade-finished-awaiting-Five')
        self.assert_one_attempt(p, 'grade')

    def test_blocked_partial_grade_parks(self):
        p = self.package(stage='grade')
        self.partial('BLOCKED: grade dependency absent')
        self.drive(p, 100)
        self.drive(p, 201)
        self.assertEqual(p['blocked_reason'], 'BLOCKED: grade dependency absent')
        self.assertFalse(p.get('awaiting_five'))
        self.assert_one_attempt(p, 'grade')

    def test_dead_launch_retry_and_second_dead_block_unchanged(self):
        p = self.package()
        (self.jobdir / 'status.txt').unlink()
        self.drive(p, 100)
        self.drive(p, 699)
        self.assertIsNotNone(p['work_orders']['build']['job'])
        self.drive(p, 700)
        w = p['work_orders']['build']
        self.assertIsNone(w['job'])
        self.assertEqual([e['event'] for e in p['events']],
                         ['dead-launch-detected', 'retry-pending-on-another-seat'])
        retry = {**w['attempts'][0], 'job_id': 'retry', 'seat': 2, 'launched_at': 701}
        with patch.object(c.time, 'time', return_value=701), patch.object(c, 'remote', side_effect=self.with_brief(lambda cfg: retry)) as remote:
            c.drive(p, set())
        self.assertEqual(remote.call_args.args[0]['op'], 'launch')
        self.assertEqual(remote.call_args.args[0]['seat'], 2)
        self.drive(p, 702)
        self.drive(p, 1302)
        self.assertEqual(p['blocked_reason'], 'second dead launch')
        self.assertEqual(len(w['attempts']), 2)
        self.assertEqual(len(w['dead_attempts']), 2)

    def test_complete_results_keep_existing_early_finish(self):
        p = self.package()
        self.partial()
        (self.work / 'artifact').write_text('Complete artifact')
        (self.jobdir / 'result.txt').write_text('Complete results')
        self.drive(p, 100)
        self.drive(p, 145)
        self.assertEqual(p['state'], 'built')
        self.assertTrue(p['awaiting_five'])
        self.assert_one_attempt(p)

    def test_timeout_is_relative_to_job_launch(self):
        p = self.package()
        p['work_orders']['build']['job']['launched_at'] = 300
        self.partial()
        for now in (400, 500):
            self.drive(p, now)
            self.assertEqual(p['state'], 'building')
        self.drive(p, 501)
        self.assertEqual(p['state'], 'built')
        self.assert_one_attempt(p)

    def test_partial_grade_keeps_manifest_rehash(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                self.calls.clear()
                p = self.package(stage='grade', folder=True)
                artifact = self.work / 'build.txt'
                artifact.write_text('Bound build bytes')
                sha = hashlib.sha256(artifact.read_bytes()).hexdigest()
                p['build_artifact_dir'] = str(self.work)
                p['deliverable_manifest'] = {'build.txt': sha}
                payload = json.dumps(p['deliverable_manifest'], sort_keys=True, separators=(',', ':'))
                p['deliverable_manifest_sha256'] = hashlib.sha256(payload.encode()).hexdigest()
                p['work_orders']['grade']['dependencies'] = [
                    {'path': 'build.txt', 'sha256': sha, 'source_path': str(artifact)}]
                cfg = c.configuration(p, 'grade', 1)
                self.assertTrue(self.fixture({**cfg, 'op': 'prepare-grade'})['ok'])
                (Path(p['grade_folder']) / 'RESULTS.md').write_text('Partial grade results')
                self.drive(p, 100)
                if changed:
                    artifact.write_text('Build changed after grade preparation')
                self.drive(p, 201)
                self.assertIn('rehash-grade', [x['op'] for x in self.calls])
                if changed:
                    self.assertEqual(p['state'], 'blocked')
                    self.assertFalse(p['work_orders']['grade']['verdict_accepted'])
                    self.assertTrue(p['work_orders']['grade']['void_reason'].startswith('grade void:'))
                    self.assertFalse(p.get('awaiting_five'))
                else:
                    self.assertTrue(p['awaiting_five'])
                    self.assertEqual(p['deliverable_rehash']['outcome'], 'match')
                self.assert_one_attempt(p, 'grade')
                # Each subcase gets an isolated prepared folder.
                shutil.rmtree(self.root / 'grade')
