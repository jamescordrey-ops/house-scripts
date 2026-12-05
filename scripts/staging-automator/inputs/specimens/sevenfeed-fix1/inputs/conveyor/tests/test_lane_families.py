"""C4 self-checks. Only scratch roots and fixture transports; no real launches."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import conveyor as c
import lane_ctl as lane
from tests.test_conveyor import Scratch
from tests.test_core_hardening import record, launch, evidence


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class FamilyTests(Scratch):
    def setUp(self):
        super().setUp()
        self.work = self.root / 'work'
        self.work.mkdir()
        self.jobroot = self.root / 'job'
        self.jobroot.mkdir()
        self.now = 100
        self.calls = []
        clock = patch.object(c.time, 'time', side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        net = patch.object(c, 'remote', side_effect=self.transport)
        net.start()
        self.addCleanup(net.stop)

    def external(self, grade=False):
        p = record(grade=grade)
        p.update(driver='external', family='claude', model='opus', work_dir=str(self.work))
        for stage, w in p['work_orders'].items():
            brief = self.work / (stage + '.md')
            brief.write_text('# Pinned ' + stage.title() + ' fixture brief\n')
            root = self.jobroot if stage == 'build' else self.root / 'grade-job'
            root.mkdir(exist_ok=True)
            (root / 'status.txt').write_text('RUNNING fixture\n')
            (root / 'result.txt').write_text('started fixture\n')
            w.update(brief_path=str(brief), brief_sha256=sha(brief), dependencies=[],
                     job_root=str(root), job_started_at=1)
        return p

    def transport(self, cfg):
        self.calls.append(copy.deepcopy(cfg))
        if cfg['op'] == 'launch':
            raise AssertionError('external fixture may never launch')
        with patch.object(lane, 'run', side_effect=AssertionError('no subprocess')):
            return lane.action(cfg, self.root, self.root)

    def register(self, p):
        submission = self.root / 'submission.json'
        submission.write_text(json.dumps(p))
        source = Path(c.__file__).with_name('register.py').read_text().replace(
            "root = Path('/srv/archive/windmill-stack/pilot/conveyor')", 'root = Path(' + repr(str(self.root)) + ')')
        with patch('sys.argv', ['register.py', str(submission)]), patch('builtins.print'):
            exec(compile(source, 'register.py', 'exec'), {})
        return json.loads((self.root / 'packages' / (p['package_id'] + '.json')).read_text())

    def done(self, p, stage='build', line='DONE fixture'):
        w = p['work_orders'][stage]
        work = Path(p['grade_folder']) if stage == 'grade' else self.work
        for name in w['result_paths']:
            (work / name).write_text(line + '\nfixture output')
        (Path(w['job_root']) / 'result.txt').write_text(line)

    def finish(self, p):
        c.drive(p, set())
        self.now += 46
        c.drive(p, set())

    def test_external_observes_done_without_launch_and_preserves_pin(self):
        p = self.register(self.external())
        c.drive(p, set())
        self.assertEqual(p['state'], 'building')
        self.assertFalse(p.get('awaiting_five'))
        self.done(p)
        self.finish(p)
        self.assertEqual(p['state'], 'built')
        self.assertTrue(p['awaiting_five'])
        self.assertEqual(c.work_order_pin(p), p['work_order_pin'])
        self.assertEqual({x['op'] for x in self.calls}, {'external-probe'})
        self.assertNotIn('job', p['work_orders']['build'])

    def test_external_blocked_line_parks_before_grade(self):
        p = self.register(self.external(True))
        # BLOCKED parks even if the blocked builder cannot supply all artifacts.
        (self.jobroot / 'result.txt').write_text('  BLOCKED missing input\n')
        c.drive(p, set())
        self.assertEqual(p['state'], 'blocked')
        self.assertEqual(p['blocked_reason'], 'BLOCKED missing input')
        self.assertNotIn('prepare-grade', [x['op'] for x in self.calls])

    def test_external_grade_end_to_end_and_rehash(self):
        p = self.register(self.external(True))
        self.done(p)
        self.finish(p)
        c.drive(p, set())
        self.assertEqual(p['state'], 'grading')
        self.done(p, 'grade')
        self.finish(p)
        self.assertTrue(p['awaiting_five'])
        self.assertTrue(p['deliverable_rehash']['ok'])
        self.assertTrue(p['work_orders']['grade']['verdict_accepted'])
        self.assertNotIn('launch', [x['op'] for x in self.calls])

    def test_external_mutation_voids_grade(self):
        p = self.register(self.external(True))
        self.done(p)
        self.finish(p)
        c.drive(p, set())
        (self.work / 'artifact').write_text('altered during grade')
        self.done(p, 'grade')
        self.finish(p)
        self.assertEqual(p['state'], 'blocked')
        self.assertIn('grade void', p['blocked_reason'])
        self.assertFalse(p.get('awaiting_five'))
        self.done(p)  # Restoring original bytes cannot rehabilitate a void grade.
        p['state'] = 'grading'
        c.drive(p, set())
        self.assertEqual(p['state'], 'blocked')
        self.assertFalse(p.get('awaiting_five'))

    def test_missing_and_stale_roots_park(self):
        for kind in ('missing', 'stale'):
            with self.subTest(kind=kind):
                p = self.external()
                w = p['work_orders']['build']
                if kind == 'missing':
                    w['job_root'] += '-absent'
                else:
                    w['job_started_at'] = 10
                    for carrier in ('status.txt', 'result.txt'):
                        os.utime(self.jobroot / carrier, (1, 1))
                    os.utime(self.jobroot, (1, 1))
                c.drive(p, set())
                self.assertEqual(p['state'], 'blocked')
                self.assertIn(kind, p['blocked_reason'])

    def test_old_result_cannot_complete_new_job(self):
        p = self.external()
        self.done(p)
        os.utime(self.jobroot / 'result.txt', (0, 0))
        c.drive(p, set())
        self.assertEqual(p['state'], 'blocked')
        self.assertIn('stale', p['blocked_reason'])

    def test_external_input_hash_is_checked(self):
        p = self.register(self.external())
        Path(p['work_orders']['build']['brief_path']).write_text('changed input')
        c.drive(p, set())
        self.assertEqual(p['state'], 'blocked')
        self.assertIn('hash mismatch', p['blocked_reason'])

    def test_external_configuration_tamper_blocks_before_probe(self):
        for key, value in (('job_root', '/other/root'), ('job_started_at', 2), ('model', 'sonnet')):
            p = self.external()
            p['work_order_pin'] = c.work_order_pin(p)
            p['work_orders']['build'][key] = value
            self.calls.clear()
            c.drive(p, set())
            self.assertEqual(p['state'], 'blocked')
            self.assertIn('work_order_pin mismatch', p['blocked_reason'])
            self.assertFalse(self.calls)

    def test_all_family_model_sets_and_defaults(self):
        for family, models in [('codex', ['gpt-6.2-sol', 'gpt-6.2-astra', 'gpt-6.1-terra']),
                               ('claude', ['opus', 'sonnet', 'fable']),
                               ('hermes', ['assigned-model']), ('dsh', ['assigned-model']), ('five', ['assigned-model'])]:
            for model in models:
                p = self.external()
                p.update(family=family, model=model)
                c.validate(p)
        p = record(grade=False)
        p.pop('driver')
        c.validate(p)
        with patch.object(c, 'remote', side_effect=self.with_brief(launch)):
            c.drive(p, set())
        self.assertEqual(p['state'], 'building')

    def test_wrong_family_models_refused_at_registration(self):
        for family, model in [('codex', 'opus'), ('claude', 'gpt-6.2-astra'), ('hermes', ''), ('five', None), ('unknown', 'model')]:
            p = self.external()
            p.update(family=family, model=model)
            with self.assertRaises(ValueError):
                self.register(p)
            self.assertFalse(self.path.exists())

    def test_62_sol_registers_and_writes_record(self):
        p = self.external()
        p.update(family='codex', model='gpt-6.2-sol')
        saved = self.register(p)
        self.assertTrue(self.path.is_file())
        self.assertEqual(saved['model'], 'gpt-6.2-sol')

    def test_62_astra_work_order_passes_validation(self):
        p = self.external()
        p.update(family='codex', model='gpt-6.2-sol')
        p['work_orders']['build']['model'] = 'gpt-6.2-astra'
        c.validate(p)

    def test_retired_61_sol_refused_without_writing_record(self):
        p = self.external()
        p.update(family='codex', model='gpt-6.1-sol')
        with self.assertRaisesRegex(ValueError, 'unsupported model for family codex'):
            self.register(p)
        self.assertFalse(self.path.exists())

    def test_non_codex_cannot_use_conveyor_launch(self):
        p = self.external()
        p['driver'] = 'conveyor'
        with self.assertRaisesRegex(ValueError, 'external'):
            self.register(p)

    def test_grade_folder_registration_rejects_same_overlap_and_symlink(self):
        for field in ('grade_folder', 'work_dir'):
            p = self.external(True)
            if field == 'grade_folder':
                p[field] = str(self.work)
            else:
                p['work_orders']['grade'][field] = str(self.work)
            with self.assertRaisesRegex(ValueError, 'overlaps'):
                self.register(p)
        p = self.external(True)
        link = self.root / 'link'
        link.symlink_to(self.work, target_is_directory=True)
        p['grade_folder'] = str(link)
        with self.assertRaisesRegex(ValueError, 'symlink'):
            self.register(p)
        self.assertFalse(self.path.exists())

    def manifest_record(self):
        p = self.external(True)
        self.done(p)
        manifest = self.work / 'manifest.json'
        manifest.write_text(json.dumps({n: sha(self.work / n) for n in ('RESULTS.md', 'artifact')}))
        p['work_orders']['build'] = {'manifest_path': str(manifest), 'manifest_sha256': sha(manifest)}
        return p

    def test_grade_only_manifest_verifies_at_registration_and_reaches_grade(self):
        p = self.register(self.manifest_record())
        self.assertEqual(p['state'], 'built')
        self.assertTrue(p['manifest_verification']['ok'])
        self.assertEqual(p['work_order_pin'], c.work_order_pin(p))
        c.drive(p, set())
        self.assertEqual(p['state'], 'grading')
        self.done(p, 'grade')
        self.finish(p)
        self.assertTrue(p['awaiting_five'])
        self.assertTrue(p['deliverable_rehash']['ok'])
        self.assertNotIn('launch', [x['op'] for x in self.calls])

    def test_grade_only_bad_manifest_and_deliverable_refused(self):
        for kind in ('manifest', 'artifact', 'escape'):
            p = self.manifest_record()
            if kind == 'manifest':
                Path(p['work_orders']['build']['manifest_path']).write_text('{}')
            elif kind == 'artifact':
                (self.work / 'artifact').write_text('corrupt')
            else:
                path = Path(p['work_orders']['build']['manifest_path'])
                path.write_text(json.dumps({'../escape': 'a' * 64}))
                p['work_orders']['build']['manifest_sha256'] = sha(path)
            with self.assertRaises(ValueError):
                self.register(p)
            self.assertFalse(self.path.exists())

    def test_manifest_build_can_use_conveyor_grade(self):
        p = self.manifest_record()
        p.update(driver='conveyor', family='codex', model='gpt-6.2-sol')
        p = self.register(p)
        real = self.transport
        def transport(cfg):
            if cfg['op'] == 'launch':
                return launch(cfg)
            return real(cfg)
        with patch.object(c, 'remote', side_effect=self.with_brief(transport)):
            c.drive(p, set())
        self.assertEqual(p['state'], 'grading')
        self.assertEqual(len(p['work_orders']['grade']['attempts']), 1)
        self.assertNotIn('attempts', p['work_orders']['build'])

    def test_built_by_five_status_and_pin(self):
        p = self.external()
        p['built_by_five'] = True
        p = self.register(p)
        result = subprocess.run([sys.executable, str(Path(c.__file__).with_name('ops.py')), 'status', 'pkg'],
                                env={**os.environ, 'CONVEYOR_ROOT': str(self.root)}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['built_by_five'])
        p['built_by_five'] = False
        self.assertNotEqual(c.work_order_pin(p), p['work_order_pin'])

    def test_five_and_safety_require_other_family_before_external_grade(self):
        for flag in ('built_by_five', 'safety_path'):
            p = self.external(True)
            p[flag] = True
            p['grade_folder'] = str(self.root / 'isolated')
            self.done(p)
            self.finish(p)
            c.drive(p, set())
            self.assertEqual(p['state'], 'blocked')
            self.assertIn('model family', p['blocked_reason'])
        p = self.external(True)
        p.update(safety_path=True, grade_folder=str(self.root / 'other-grade'))
        p['work_orders']['grade'].update(family='codex', model='gpt-6.2-astra')
        self.done(p)
        self.finish(p)
        c.drive(p, set())
        self.assertEqual(p['state'], 'grading')

    def test_pre_c4_record_still_drives_same_sequence(self):
        p = record()
        before_pin = c.work_order_pin(p)
        def transport(cfg):
            self.calls.append(cfg['op'])
            if cfg['op'] == 'launch':
                return launch(cfg)
            if cfg['op'] == 'rehash-grade':
                return {'ok': True, 'outcome': 'match', 'checks': []}
            self.assertEqual(cfg['op'], 'probe')
            ev = evidence(True)
            receipt = ev['deliverables']['RESULTS.md']
            ev['deliverables'] = {name: dict(receipt, mtime=cfg['job']['launched_at'])
                                  for name in cfg['result_paths']}
            return ev
        with patch.object(c, 'remote', side_effect=self.with_brief(transport)):
            for now in (100, 101, 147, 148, 149, 195):
                self.now = now
                c.drive(p, set())
        self.assertEqual(self.calls, ['launch', 'probe', 'probe', 'launch', 'probe', 'probe', 'rehash-grade'])
        self.assertTrue(p['awaiting_five'])
        self.assertNotIn('family', p)
        self.assertEqual(before_pin, c.work_order_pin(p))

    def test_cycle_releases_terminal_seats_and_preserves_active_reservations(self):
        real_atomic = c.atomic
        def atomic(path, value):
            real_atomic(self.root / 'shadow.json' if str(path).startswith('/shadow/') else path, value)
        for state in ('rejected', 'accepted', 'cancelled', 'blocked', 'building'):
            with self.subTest(state=state):
                holder = record('a-holder', grade=False)
                cfg = c.configuration(holder, 'build', 1)
                cfg['attempt_id'] = 'holder-build-1'
                job = launch(cfg)
                holder['state'] = state
                holder['work_orders']['build'].update(job=job, state='running', attempts=[job])
                waiting = record('z-waiting', grade=False)
                waiting['seat_pool'] = [1]
                for p in (holder, waiting):
                    real_atomic(self.root / 'packages' / (p['package_id'] + '.json'), p)
                def transport(cfg):
                    return launch(cfg) if cfg['op'] == 'launch' else evidence()
                with patch.object(c, 'atomic', side_effect=atomic), patch.object(c, 'remote', side_effect=self.with_brief(transport)):
                    c.cycle()
                saved = json.loads((self.root / 'packages/z-waiting.json').read_text())
                self.assertEqual(saved['state'], 'queued' if state == 'building' else 'building')
                unchanged = json.loads((self.root / 'packages/a-holder.json').read_text())
                self.assertEqual(unchanged['state'], state)

    def test_external_observation_survives_record_reload(self):
        p = self.register(self.external(True))
        self.done(p)
        c.drive(p, set())
        # A normal cycle writes its final observation; simulate a durable restart.
        c.atomic(self.path, p)
        p = json.loads(self.path.read_text())
        self.now += 46
        c.drive(p, set())
        c.atomic(self.path, p)
        p = json.loads(self.path.read_text())
        c.drive(p, set())
        self.assertEqual(p['state'], 'grading')
        self.done(p, 'grade')
        self.finish(p)
        self.assertTrue(p['awaiting_five'])
        self.assertEqual(p['work_order_pin'], c.work_order_pin(p))
        self.assertEqual(len(p['work_orders']['grade']['bound_dependencies']), 2)

    def test_external_partial_and_changing_results_wait(self):
        p = self.register(self.external())
        (self.jobroot / 'result.txt').write_text('DONE fixture')
        self.finish(p)
        self.assertFalse(p.get('awaiting_five'))
        self.done(p)
        c.drive(p, set())
        self.now += 46
        (self.work / 'artifact').write_text('new contents')
        c.drive(p, set())
        self.assertFalse(p.get('awaiting_five'))
        self.now += 46
        c.drive(p, set())
        self.assertTrue(p['awaiting_five'])

    def test_external_missing_done_times_out_without_retry(self):
        p = self.external()
        self.now = 1000
        c.drive(p, set())
        self.assertEqual(p['state'], 'blocked')
        self.assertIn('stale', p['blocked_reason'])
        self.assertNotIn('attempts', p['work_orders']['build'])

    def test_external_unknown_transport_retains_stage_and_pin(self):
        p = self.register(self.external())
        with patch.object(c, 'remote', side_effect=c.TransportError('fixture unavailable')):
            with self.assertRaises(c.TransportError):
                c.drive(p, set())
        self.assertEqual(p['state'], 'queued')
        self.assertEqual(p['work_order_pin'], c.work_order_pin(p))
        self.assertNotIn('intent', p['work_orders']['build'])

    def test_legacy_stage_model_overrides_remain_valid(self):
        p = record()
        p['model'] = 'unused-legacy-default'
        for w in p['work_orders'].values():
            w['model'] = 'gpt-6.2-sol'
        c.validate(p)

    def test_cycle_external_family_visible_and_does_not_reserve_codex(self):
        p = self.external()
        c.atomic(self.path, p)
        real_atomic = c.atomic
        def atomic(path, value):
            real_atomic(self.root / 'shadow.json' if str(path).startswith('/shadow/') else path, value)
        with patch.object(c, 'atomic', side_effect=atomic):
            c.cycle()
        snapshot = json.loads((self.root / 'state-latest.json').read_text())
        self.assertEqual(snapshot['lanes'][0]['lane'], 'claude')
        self.assertEqual(snapshot['lanes'][0]['evidence']['job_root'], str(self.jobroot))
        self.assertEqual(snapshot['lanes'][0]['evidence']['unit_state'], 'unknown')
        self.assertNotIn('job', snapshot['packages']['pkg']['work_orders']['build'])

    def test_registration_default_driver_drives_and_reports(self):
        p = record(grade=False)
        p.pop('driver')
        p = self.register(p)
        real_atomic = c.atomic
        def atomic(path, value):
            real_atomic(self.root / 'shadow.json' if str(path).startswith('/shadow/') else path, value)
        with patch.object(c, 'atomic', side_effect=atomic), patch.object(c, 'remote', side_effect=self.with_brief(launch)):
            c.cycle()
        saved = json.loads(self.path.read_text())
        self.assertEqual(saved['state'], 'building')
        self.assertEqual(saved['work_order_pin'], c.work_order_pin(saved))
        self.assertEqual(json.loads((self.root / 'state-latest.json').read_text())['lanes'][0]['evidence']['driver'], 'conveyor')

    def test_terminal_unresolved_intent_does_not_reserve_seat(self):
        holder = record('a-holder', grade=False)
        holder['state'] = 'rejected'
        holder['work_orders']['build']['intent'] = c.configuration(holder, 'build', 1)
        waiting = record('z-waiting', grade=False)
        waiting['seat_pool'] = [1]
        for p in (holder, waiting):
            c.atomic(self.root / 'packages' / (p['package_id'] + '.json'), p)
        real_atomic = c.atomic
        def atomic(path, value):
            real_atomic(self.root / 'shadow.json' if str(path).startswith('/shadow/') else path, value)
        with patch.object(c, 'atomic', side_effect=atomic), patch.object(c, 'remote', side_effect=self.with_brief(launch)):
            c.cycle()
        self.assertEqual(json.loads((self.root / 'packages/z-waiting.json').read_text())['state'], 'building')

    def test_default_driver_pins_stage_overrides(self):
        p = record(grade=False)
        p.pop('driver')
        pin = c.work_order_pin(p)
        p['work_orders']['build']['work_dir'] = '/other/work'
        self.assertNotEqual(pin, c.work_order_pin(p))

    def test_external_record_rejects_credential_fields_without_echoing_values(self):
        for field in ('env', 'environment', 'credentials', 'api_key', 'password', 'token'):
            p = self.external()
            p['work_orders']['build'][field] = 'fixture-redacted'
            with self.assertRaisesRegex(ValueError, 'fields are forbidden') as error:
                self.register(p)
            self.assertNotIn('fixture-redacted', str(error.exception))
            self.assertFalse(self.path.exists())
