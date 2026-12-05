"""C3 self-checks: temporary folders, fixture transport, no real launches."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import conveyor as c
import lane_ctl as lane
from tests.test_conveyor import Scratch
from tests.test_core_hardening import record, launch


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class IndependenceTests(Scratch):
    def setUp(self):
        super().setUp()
        self.work = self.root / 'work'
        self.work.mkdir()
        self.home = self.root / 'home'
        self.home.mkdir()
        self.lane_root = self.home / 'markers'
        self.lane_root.mkdir()
        self.now = 100
        self.calls = []
        self.p = record()
        self.p['work_dir'] = str(self.work)
        self.p['grade_folder'] = str(self.root / 'work-grade-pkg')
        self.p['work_orders']['grade']['model'] = 'gpt-6.2-astra'
        for stage, order in self.p['work_orders'].items():
            brief = self.work / (stage + '.md')
            brief.write_text('Pinned ' + stage + ' instructions')
            order.update(brief_path=str(brief), brief_sha256=sha(brief))
            order['dependencies'] = []
        inp = self.work / 'inputs/reference.txt'
        inp.parent.mkdir()
        inp.write_text('listed reference')
        self.p['work_orders']['grade']['dependencies'] = [{'path': 'inputs/reference.txt', 'sha256': sha(inp)}]
        for name in self.p['work_orders']['build']['result_paths']:
            (self.work / name).write_text('deliverable ' + name)
        (self.work / 'builder-notes.txt').write_text('private builder notes')
        (self.work / '.session').write_text('scratch')
        self.p['work_order_pin'] = c.work_order_pin(self.p)
        cfg = c.configuration(self.p, 'build', 1)
        cfg['attempt_id'] = 'pkg-build-1'
        job = {**launch(cfg, 0), 'model': cfg['model']}
        self.p['state'] = 'building'
        self.p['work_orders']['build'].update(job=job, attempts=[job], state='running')
        for ctx in (patch.object(c, 'remote', side_effect=self.transport),
                    patch.object(c.time, 'time', side_effect=lambda: self.now),
                    patch.object(lane, 'run', return_value=subprocess.CompletedProcess([], 0, 'inactive', ''))):
            ctx.start()
            self.addCleanup(ctx.stop)

    def transport(self, cfg):
        self.calls.append(copy.deepcopy(cfg))
        if cfg['op'] in ('prepare-grade', 'rehash-grade'):
            return lane.action(cfg, self.home, self.lane_root)
        if cfg['op'] == 'launch':
            if 'grade_context' in cfg:
                self.assertTrue(lane.grade_files(cfg)['ok'])
                # Check every input using the actual lane preflight path below.
            return {**launch(cfg, self.now), 'model': cfg['model'], 'work_dir': cfg['work_dir']}
        # Real filesystem probe with fake systemctl/tmux. No external process runs.
        cfg = copy.deepcopy(cfg)
        jobdir = self.root / (cfg['work_order_id'] + '-job')
        jobdir.mkdir(exist_ok=True)
        (jobdir / 'result.txt').write_text('done')
        (jobdir / 'transcript.txt').write_text('steady transcript')
        cfg['job'].update(job_dir=str(jobdir), unit='fixture.service')
        return lane.action(cfg, self.home, self.lane_root)

    def drive(self):
        c.drive(self.p, set())

    def finish_build(self):
        self.drive()  # First observation starts the quiet clock.
        self.now += 46
        self.drive()
        self.assertEqual(self.p['state'], 'built')
        self.assertEqual(self.p['work_order_pin'], c.work_order_pin(self.p))

    def start_grade(self):
        self.finish_build()
        self.drive()
        self.assertEqual(self.p['state'], 'grading')
        return Path(self.p['grade_folder'])

    def finish_grade(self):
        (Path(self.p['grade_folder']) / 'GRADE.md').write_text('ACCEPT\nfixture verdict')
        self.drive()
        self.now += 46
        self.drive()

    def test_folder_only_declared_inputs_and_manifest(self):
        self.finish_build()
        folder = Path(self.p['grade_folder'])
        self.assertEqual({str(p.relative_to(folder)) for p in folder.rglob('*') if p.is_file()},
                         {'.conveyor-deliverables.json', '.conveyor-grade-brief.md',
                          'inputs/reference.txt', 'RESULTS.md', 'artifact'})
        self.assertFalse((folder / 'builder-notes.txt').exists())
        manifest = folder / '.conveyor-deliverables.json'
        self.assertEqual(sha(manifest), self.p['deliverable_manifest_sha256'])
        self.assertEqual(json.loads(manifest.read_text()),
                         {n: sha(self.work / n) for n in ('RESULTS.md', 'artifact')})
        self.drive()
        cfg = self.calls[-1]
        self.assertEqual(cfg['work_dir'], str(folder))
        self.assertEqual(cfg['brief_path'], str(folder / '.conveyor-grade-brief.md'))
        self.assertEqual(cfg['seat'], 2)

    def test_original_mutation_voids_grade_and_never_accepts_verdict(self):
        self.start_grade()
        (self.work / 'artifact').write_text('changed while grade ran')
        self.finish_grade()
        self.assertEqual(self.p['state'], 'blocked')
        self.assertTrue(self.p['needs_five'])
        self.assertIn('grade void', self.p['blocked_reason'])
        self.assertEqual(self.p['deliverable_rehash']['outcome'], 'mismatch')
        self.assertFalse(self.p.get('awaiting_five'))
        self.assertFalse(self.p['work_orders']['grade']['verdict_accepted'])
        self.assertNotIn('grade-finished-awaiting-Five', [e['event'] for e in self.p['events']])
        # Even restoring bytes and unblocking does not rehabilitate this run.
        (self.work / 'artifact').write_text('deliverable artifact')
        self.p['state'] = 'grading'
        self.drive()
        self.assertEqual(self.p['state'], 'blocked')

    def test_grade_copy_mutation_voids_even_when_original_unchanged(self):
        folder = self.start_grade()
        (folder / 'artifact').write_text('grader changed reviewed copy')
        self.finish_grade()
        self.assertEqual(self.p['state'], 'blocked')
        self.assertEqual(self.p['deliverable_rehash']['outcome'], 'mismatch')

    def test_missing_original_voids(self):
        self.start_grade()
        (self.work / 'artifact').unlink()
        self.finish_grade()
        self.assertEqual(self.p['state'], 'blocked')
        self.assertFalse(self.p['deliverable_rehash']['ok'])

    def test_manifest_mutation_voids(self):
        folder = self.start_grade()
        (folder / '.conveyor-deliverables.json').write_text('{}')
        self.finish_grade()
        self.assertEqual(self.p['state'], 'blocked')
        self.assertIn('manifest changed', self.p['blocked_reason'])

    def test_matching_rehash_awaits_five(self):
        self.start_grade()
        self.finish_grade()
        self.assertEqual(self.p['state'], 'grading')
        self.assertTrue(self.p['awaiting_five'])
        self.assertTrue(self.p['work_orders']['grade']['verdict_accepted'])
        self.assertEqual(self.p['deliverable_rehash']['outcome'], 'match')
        self.assertEqual(len(self.p['deliverable_rehash']['checks']), 4)

    def test_safety_same_family_refuses_without_attempt(self):
        for model in ('gpt-6.2-sol',):
            with self.subTest(model=model):
                p = copy.deepcopy(self.p)
                p.update(safety_path=True, state='built')
                p['work_orders']['grade']['model'] = model
                p['work_order_pin'] = c.work_order_pin(p)
                with patch.object(c, 'remote', side_effect=AssertionError('grade must not launch')):
                    c.drive(p, set())
                self.assertEqual(p['state'], 'blocked')
                self.assertIn('model family', p['blocked_reason'])
                self.assertFalse(p['work_orders']['grade'].get('attempts'))
                self.assertNotIn('intent', p['work_orders']['grade'])

    def test_safety_different_family_launches(self):
        self.p['safety_path'] = True
        self.p['work_order_pin'] = c.work_order_pin(self.p)
        self.start_grade()
        self.assertEqual(self.p['work_orders']['grade']['job']['model'], 'gpt-6.2-astra')
        self.assertEqual(len(self.p['work_orders']['grade']['attempts']), 1)

    def test_non_safety_same_family_uses_different_seat(self):
        self.p['work_orders']['grade']['model'] = 'gpt-6.2-sol'
        self.p['work_order_pin'] = c.work_order_pin(self.p)
        self.start_grade()
        self.assertEqual(self.p['work_orders']['grade']['job']['seat'], 2)

    def test_legacy_no_new_fields_completes(self):
        self.p.pop('grade_folder')
        self.p['work_order_pin'] = c.work_order_pin(self.p)
        self.finish_build()
        manifest = {name: sha(self.work / name)
                    for name in self.p['work_orders']['build']['result_paths']}
        self.assertEqual(self.p['deliverable_manifest'], manifest)
        payload = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
        self.assertEqual(self.p['deliverable_manifest_sha256'], hashlib.sha256(payload).hexdigest())
        self.drive()
        (self.work / 'GRADE.md').write_text('ACCEPT')
        self.drive()
        self.now += 46
        self.drive()
        self.assertTrue(self.p['awaiting_five'])
        self.assertEqual(self.p['deliverable_rehash']['outcome'], 'match')

    def test_pinned_dependency_mismatch_parks_before_launch(self):
        (self.work / 'inputs/reference.txt').write_text('changed reference')
        self.drive()
        self.now += 46
        self.drive()
        self.assertEqual(self.p['state'], 'blocked')
        self.assertIn('source hash mismatch', self.p['blocked_reason'])
        self.assertFalse(self.p['work_orders']['grade'].get('attempts'))

    def test_existing_notes_in_grade_folder_refused_without_deleting(self):
        folder = Path(self.p['grade_folder'])
        folder.mkdir()
        note = folder / 'old-builder-notes'
        note.write_text('keep evidence')
        self.drive()
        self.now += 46
        self.drive()
        self.assertEqual(self.p['state'], 'blocked')
        self.assertEqual(note.read_text(), 'keep evidence')

    def test_prepare_lost_response_recovers_same_manifest(self):
        real = self.transport
        def lost(cfg):
            result = real(cfg)
            if cfg['op'] == 'prepare-grade':
                raise c.TransportError('fixture reply lost')
            return result
        self.drive()
        self.now += 46
        with patch.object(c, 'remote', side_effect=lost):
            with self.assertRaises(c.TransportError):
                self.drive()
        saved = json.loads((self.root / 'packages/pkg.json').read_text())
        self.assertEqual(saved['state'], 'built')
        self.p = saved
        manifest = self.p['deliverable_manifest_sha256']
        self.drive()
        self.assertEqual(self.p['state'], 'grading')
        self.assertEqual(self.p['deliverable_manifest_sha256'], manifest)
        self.assertEqual(len(self.p['work_orders']['grade']['bound_dependencies']), 2)

    def test_grade_folder_symlink_and_overlap_refused(self):
        for path in (str(self.work), str(self.work / 'grade'), str(self.root)):
            cfg = {'work_dir': path, 'grade_context': {'build_work_dir': str(self.work),
                   'manifest': {}, 'sha256': hashlib.sha256(b'{}').hexdigest()}}
            with self.assertRaisesRegex(ValueError, 'overlaps'):
                lane.grade_files(cfg, True)
        link = self.root / 'linked-grade'
        link.symlink_to(self.work, target_is_directory=True)
        cfg['work_dir'] = str(link)
        with self.assertRaisesRegex(ValueError, 'non-symlink'):
            lane.grade_files(cfg, True)

    def test_optional_safety_field_validation_and_pin(self):
        c.validate(self.p)
        for value in (True, False):
            p = copy.deepcopy(self.p)
            p['safety_path'] = value
            c.validate(p)
            self.assertNotEqual(c.work_order_pin(p), self.p['work_order_pin'])
        for value in (None, 0, 1, 'true'):
            p['safety_path'] = value
            with self.assertRaisesRegex(ValueError, 'safety_path'):
                c.validate(p)

    def test_registration_initializes_isolation_without_changing_validation(self):
        # Execute the actual registration script against a scratch queue.
        p = record('registration')
        submission = self.root / 'registration.json'
        submission.write_text(json.dumps(p))
        source = Path(c.__file__).with_name('register.py').read_text()
        source = source.replace("root = Path('/srv/archive/windmill-stack/pilot/conveyor')", 'root = Path(' + repr(str(self.root)) + ')')
        with patch('sys.argv', ['register.py', str(submission)]), patch('builtins.print'):
            exec(compile(source, 'register.py', 'exec'), {})
        saved = json.loads((self.root / 'packages/registration.json').read_text())
        self.assertEqual(saved['grade_folder'], '/scratch/work-grade-registration')
        self.assertEqual(saved['work_order_pin'], c.work_order_pin(saved))
        self.assertNotIn('safety_path', saved)

    def test_actual_grade_launch_uses_copied_brief_and_folder(self):
        self.finish_build()
        cfg = c.configuration(self.p, 'grade', 2)
        cfg.update(attempt_id='fixture-grade-1', prior_jobs=[])
        driver = self.home / 'house-scripts/scripts/codex-rc-job-seat2.sh'
        driver.parent.mkdir(parents=True)
        driver.write_text('fixture only; never executed')
        base = self.home / 'codex-jobs-seat2'
        commands = []
        def command(argv):
            commands.append(argv)
            if argv[0] == 'systemd-run':
                (base / 'fixture-job').mkdir()
            return subprocess.CompletedProcess(argv, 0, 'running', '')
        with patch.object(lane, 'run', side_effect=command), \
                patch.object(lane.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')):
            rec = lane.action(cfg, self.home, self.lane_root)
        self.assertTrue(rec['ok'])
        argv = rec['driver_argv']
        self.assertEqual(argv[argv.index('--dir') + 1], self.p['grade_folder'])
        brief = argv[argv.index('--brief') + 1]
        self.assertTrue(Path(brief).is_absolute())
        self.assertEqual(sha(brief), cfg['brief_sha256'])
        self.assertEqual(len([a for a in commands if a[0] == 'systemd-run']), 1)

    def test_symlink_input_and_empty_scratch_directory_refused(self):
        for kind in ('symlink', 'empty-dir'):
            with self.subTest(kind=kind):
                self.finish_build() if self.p['state'] == 'building' else None
                folder = Path(self.p['grade_folder'])
                bad = folder / 'unlisted'
                if kind == 'symlink':
                    bad.symlink_to(self.work / 'builder-notes.txt')
                else:
                    bad.mkdir()
                cfg = c.configuration(self.p, 'grade', 2)
                result = lane.action({**cfg, 'op': 'prepare-grade'}, self.home, self.lane_root)
                self.assertFalse(result['ok'])
                self.assertIn('unexpected existing', result['reason'])
                if bad.is_symlink():
                    bad.unlink()
                else:
                    bad.rmdir()


if __name__ == '__main__':
    unittest.main()
