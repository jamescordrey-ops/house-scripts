import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import grade_dispatcher as gd
import grade_host as host
import lane_watcher as lw
import safety_net


class GradeDispatcherTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.addCleanup(patch.stopall)
        patch('subprocess.run', side_effect=AssertionError('offline test')).start()
        patch.object(lw, 'production_action').start()
        self.time = dt.datetime(2026, 11, 17, 20, tzinfo=ZoneInfo('America/New_York')).timestamp()
        self.jobs = self.root / 'codex-jobs-seat2'
        self.jobs.mkdir()
        self.job = self.jobs / '20261117-200000-12345'
        self.job.mkdir()
        self.stream = self.root / 'package'
        self.stream.mkdir()
        self.pin_path = self.root / 'grades' / 'package' / host.PIN
        self.follow_on = self.stream / 'follow-on.json'
        self.spec = {
            'package': 'package', 'builder_seat': 2, 'grade_model': 'gpt-6.2-sol',
            'grade_effort': 'medium', 'grade_excluded_seats': [2],
            'grade_staging_dir': str(self.pin_path.parent),
            'grade_brief_path': str(self.pin_path.parent / 'grade-brief.md'),
            'landing_instruction': 'Five lands after ACCEPT.',
            'observation_run_id': 'launch-run',
        }
        self.write_spec()
        (self.stream / 'candidate').mkdir()
        (self.stream / 'candidate' / 'code.py').write_text('hello\n')
        (self.stream / 'RESULTS.md').write_text('Build results\n')
        (self.stream / 'grade-brief.md').write_text('Independent grade\n')
        (self.stream / 'EVIDENCE-checklist.json').write_text(
            '{"documented_path":[{"run_id":"launch-run","status":"passed","command":"smoke"}]}')
        (self.job / 'stage-dir.txt').write_text(str(self.stream / ('.codex-rc-' + self.job.name)))
        (self.job / 'tmux-session.txt').write_text('codex-rc-' + self.job.name)
        self.finished = self.job / 'status.txt'
        self.source = {'id': 'handheld-ts/codex-jobs-seat2', 'host': 'handheld-ts',
                       'kind': 'jobs', 'path': str(self.jobs), 'grade_builder_seat': 2}
        self.conveyor = {'id': 'conveyor', 'kind': 'conveyor'}
        self.config = {
            'sources': [self.source, self.conveyor],
            'shadow': False, 'cutover': True, 'hooks_transferred': True,
            'pools': [{'kind': 'pool', 'reading': 0, 'host': 'handheld-ts'},
                      {'kind': 'pool', 'reading': 1, 'host': 'pclinux-ts'}],
            'allowance': {'kind': 'allowance'},
            'grade_dispatch': {'enabled': True, 'home': str(self.root), 'seats': [2, 3, 4],
                               'staging_root': str(self.pin_path.parent.parent),
                               'now_path': str(self.root / 'NOW.md')},
        }
        self.pools = [{'used_percent': 62, 'mtime': self.time - 10}, {'used_percent': 61, 'mtime': self.time - 30}]
        self.allowance = {'date': '2026-11-17', 'day_start_used': 60,
                          'global_daily_cap': 20, 'points_sub_budget': 20}
        self.conveyor_rows = []
        self.launches = []
        self.samples = []
        self.flags = []
        self.issues = []
        self.observer = Mock(side_effect=self.observe)
        self.watcher = self.create_watcher()
        self.watcher.poll()

    def write_spec(self):
        self.follow_on.write_text(json.dumps(self.spec))

    def reader(self, source):
        if source['kind'] == 'jobs':
            return lw.read_local(source)
        if source['kind'] == 'conveyor':
            return self.conveyor_rows
        if source['kind'] == 'pool':
            return self.pools[source['reading']]
        if source['kind'] == 'allowance':
            return self.allowance
        raise AssertionError(source)

    def create_watcher(self, directory=None):
        with (patch.object(gd.shutil, 'which', return_value='/bin/bwrap'),
              patch.object(gd.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0))):
            watcher = lw.Watcher(directory or self.root / 'state', self.config,
                                 reader=self.reader, clock=lambda: self.time)
        watcher.grade_dispatch.remote = self.remote
        watcher.grade_dispatch.observer = self.observer
        return watcher

    def remote(self, source, program):
        self.assertEqual(source, self.source)
        # Exercise serialization of the SSH Python payload. Replace only the host
        # operations that would require a driver, user service manager or seat lock.
        helper, _, response = program.rpartition('\nprint(')
        namespace = {'__name__': 'stub_host'}
        exec(helper, namespace)
        namespace.update(free_seat=lambda args: {'seat': next(iter(args['seats']), None)},
                         launch=self.launch, probe=self.probe)
        return eval(response.strip()[:-1], namespace)

    def launch(self, args):
        self.launches.append(args)
        return {'status': 'submitted'}

    def probe(self, args):
        return self.samples.pop(0) if self.samples else {'status': 'pending'}

    def observe(self, directory, config, package, run_id, pin, archive):
        self.assertEqual(run_id, 'launch-run')
        self.assertEqual(host.verify(self.pin_path.parent), pin)
        self.assertTrue(archive)
        self.assertEqual((self.stream / 'EVIDENCE-checklist.json').read_text(),
                         (self.pin_path.parent / 'EVIDENCE-checklist.json').read_text())
        return {'status': 'incomplete' if self.issues else 'complete', 'run_id': run_id,
                'flags': [{'check': check, 'evidence': 'test'} for check in self.flags],
                'checks_armed': list(self.flags), 'checks_fired': list(self.flags), 'issues': self.issues}

    def finish(self):
        self.finished.write_text('STATUS OK job=test\n')
        self.watcher.poll()

    def accepted_start(self):
        self.samples.extend([{'status': 'active', 'job': '20261117-200123-213', 'size': 100},
                             {'status': 'active', 'job': '20261117-200123-213', 'size': 140}])
        self.watcher.poll()
        self.watcher.poll()

    def wakes(self):
        return [event for file in self.watcher.directory.glob('outbox/*.json')
                for event in json.loads(file.read_text())['events'].values()]

    def state(self):
        return next(iter(self.watcher.state['grade_dispatch'].values()))

    def test_finish_stages_and_launches_grade_on_independent_seat(self):
        now = self.root / 'NOW.md'
        now.write_text('# Now\n\n## package-other\n\n## package — status\n\nKeep this.\n\n## Next\n')
        self.finish()
        self.assertEqual('submitted', self.state()['phase'])
        self.assertEqual(1, len(self.launches))
        self.assertEqual(3, self.launches[0]['seat'])
        self.assertEqual([], self.wakes())
        self.assertNotIn(host.PIN, self.pin_path.read_text())
        self.accepted_start()
        self.assertEqual('launched', self.state()['phase'])
        self.assertEqual('20261117-200123-213', self.state()['attempts'][0]['job'])
        self.assertIn('unit `' + self.launches[0]['unit'] + '`).', now.read_text())
        self.assertLess(now.read_text().index('## package — status'), now.read_text().index('Independent grade launched'))
        self.assertLess(now.read_text().index('Independent grade launched'), now.read_text().index('## Next'))

    def configure_cross_machine(self):
        grade_jobs = self.root / 'pc-jobs'
        grade_jobs.mkdir()
        grader = dict(self.source, id='pclinux-ts/codex-jobs-seat3', host='pclinux-ts',
                      path=str(grade_jobs), grade_builder_seat=3)
        self.config['sources'].append(grader)
        grade_root = self.root / 'pc-grades'
        grade_stage = grade_root / self.pin_path.parent.name
        calls = []
        (self.stream / 'grade-brief.md').unlink()

        def remote(source, program):
            helper, _, response = program.rpartition('\nprint(')
            namespace = {'__name__': 'stub_host'}
            exec(helper, namespace)
            respond = namespace['respond']

            def dispatch(operation, args):
                calls.append((source['host'], operation, args.copy()))
                if source == grader:
                    args['staging_root'] = str(grade_root)
                    args['staging'] = str(grade_stage)
                    # The builder's stream is unavailable on the grading machine.
                    args['stream'] = str(self.root / 'absent-pc-stream')
                else:
                    self.assertEqual(source, self.source)
                return respond(operation, args)

            namespace.update(free_seat=lambda args: {'seat': next(iter(args['seats']), None)},
                             launch=self.launch, probe=self.probe)
            return eval(response.strip()[:-1], namespace, {'respond': dispatch})

        self.remote = remote
        self.watcher = self.create_watcher()
        return grade_stage, calls

    def test_preplaced_cross_machine_grade_dispatches_on_grading_host(self):
        stage, calls = self.configure_cross_machine()
        shutil.copytree(self.stream, stage, ignore=shutil.ignore_patterns('follow-on.json'))
        (stage / 'grade-brief.md').write_text('Pre-placed grade\n')
        (stage / host.PIN).write_bytes(host.manifest(stage))
        pin = host.verify(stage)
        self.spec['grade_excluded_seats'] = [3]
        self.write_spec()
        self.observer.side_effect = lambda *args: {'run_id': args[3], 'status': 'complete'}

        self.finish()
        self.assertEqual('submitted', self.state()['phase'], self.state().get('reason'))
        attempt, = self.state()['attempts']
        self.assertEqual(('pclinux-ts', 4), (attempt['host'], attempt['seat']))
        self.assertEqual(pin, self.state()['pin'])
        self.assertFalse(self.pin_path.parent.exists())
        self.assertEqual([], self.wakes())

        self.watcher = self.create_watcher()
        self.accepted_start()
        self.assertEqual('launched', self.state()['phase'])
        self.assertEqual(
            ['stage', 'snapshot', 'free_seat', 'stage', 'launch', 'probe', 'probe'],
            [op for machine, op, _ in calls if machine == 'pclinux-ts' and op != 'staging_probe'])
        self.assertEqual({'discover_many', 'staging_probe'},
                         {op for machine, op, _ in calls if machine == 'handheld-ts'})
        self.assertEqual([pin, pin], [args['pin'] for _, op, args in calls if op == 'stage'])
        self.assertEqual([[4]], [args['seats'] for _, op, args in calls if op == 'free_seat'])

    def test_unpinned_preplaced_cross_machine_grade_dispatches_on_grading_host(self):
        stage, calls = self.configure_cross_machine()
        shutil.copytree(self.stream, stage, ignore=shutil.ignore_patterns('follow-on.json'))
        (stage / 'grade-brief.md').write_text('Pre-placed grade\n')
        self.assertFalse((stage / host.PIN).exists())
        self.assertFalse((self.root / 'absent-pc-stream').exists())
        expected_pin = host.sha(host.manifest(stage))
        self.spec['grade_excluded_seats'] = [3]
        self.write_spec()
        self.observer.side_effect = lambda *args: {'run_id': args[3], 'status': 'complete'}

        self.finish()
        row = self.state()
        self.assertEqual('submitted', row['phase'],
                         f"{row.get('reason')}; {len(row['attempts'])} attempts")
        attempt, = row['attempts']
        self.assertEqual(('pclinux-ts', 4), (attempt['host'], attempt['seat']))
        self.assertEqual(expected_pin, row['pin'])
        self.assertEqual(expected_pin, host.verify(stage))
        self.assertEqual(
            [('pclinux-ts', op) for op in ('stage', 'snapshot', 'free_seat', 'stage', 'launch')],
            [(machine, op) for machine, op, _ in calls
             if op not in ('discover_many', 'staging_probe')])
        self.assertEqual([None, expected_pin],
                         [args['pin'] for _, op, args in calls if op == 'stage'])

    def test_absent_grade_staging_holds_after_checking_known_hosts(self):
        _, calls = self.configure_cross_machine()
        self.finish()
        self.assertEqual('held', self.state()['phase'])
        self.assertEqual('grade-brief-missing', self.state()['reason'])
        self.assertEqual(['grade-brief-missing'], [event['reason'] for event in self.wakes()])
        self.assertEqual([], self.state()['attempts'])
        self.assertEqual([], self.launches)
        self.assertEqual(['handheld-ts', 'pclinux-ts'],
                         [machine for machine, op, _ in calls if op == 'staging_probe'])

    def test_evidence_only_explicit_map_holds_before_submission(self):
        self.spec['grade_inputs'] = {'EVIDENCE-checklist.json': 'EVIDENCE-checklist.json'}
        self.write_spec()
        self.finish()
        self.assertEqual('held', self.state()['phase'])
        self.assertEqual([], self.launches)
        self.observer.assert_not_called()
        self.assertFalse(self.pin_path.exists())
        self.assertEqual(['grade-input-inventory-missing'], [event['reason'] for event in self.wakes()])

    def test_round_one_flat_input_map_stages_and_submits(self):
        package = Path(__file__).resolve().parents[1]
        paths = json.loads((package / 'grade-inputs.json').read_text())
        for source in paths.values():
            origin = package / source
            if origin.is_dir():
                shutil.copytree(origin, self.stream / source)
            else:
                shutil.copyfile(origin, self.stream / source)
        self.write_spec()
        self.observer.side_effect = lambda *args: {'run_id': args[3], 'status': 'complete'}
        self.finish()
        stage = self.pin_path.parent
        self.assertEqual('submitted', self.state()['phase'], self.state().get('reason'))
        self.assertEqual(1, len(self.launches))
        self.assertEqual([], self.wakes())
        self.assertTrue(all((stage / target).exists() for target in paths))
        self.assertFalse((stage / 'candidate').exists())

    def test_manifest_pins_every_staged_file_including_explicit_brief(self):
        self.spec['grade_inputs'] = {name: name for name in (
            'candidate', 'RESULTS.md', 'EVIDENCE-checklist.json', 'grade-brief.md')}
        self.write_spec()
        self.finish()
        stage = self.pin_path.parent
        self.assertEqual('Independent grade\n', (stage / 'grade-brief.md').read_text())
        lines = self.pin_path.read_text().splitlines()
        self.assertCountEqual(['candidate/code.py', 'RESULTS.md', 'EVIDENCE-checklist.json', 'grade-brief.md'],
                              [line.split('  ./', 1)[1] for line in lines])
        self.assertEqual(1, len(self.launches))
        self.pin_path.write_text('\n'.join(line for line in lines if not line.endswith('./grade-brief.md')) + '\n')
        with self.assertRaisesRegex(host.Hold, 'staging-hash-mismatch'):
            host.verify(stage)

    def finish_with_stale_change_list(self, receipt_run):
        (self.stream / 'candidate' / 'README.md').write_text('# Setup\n\nRun the smoke check.\n')
        (self.stream / 'EVIDENCE-grade-changes.json').write_text('["candidate/code.py"]')
        (self.stream / 'EVIDENCE-checklist.json').write_text(json.dumps({'documented_path': [
            {'run_id': receipt_run, 'status': 'passed', 'command': 'smoke'}]}))
        observer_base = self.root / 'pilot'
        (observer_base / 'checklist').mkdir(parents=True)
        pins = {}
        for name in ('checklist/observe.py', 'checklist/rules.json'):
            (observer_base / name).write_bytes(b'fixture\n')
            pins[name] = host.sha(b'fixture\n')
        self.config['grade_dispatch'].update(observer_base=str(observer_base), observer_pins=pins)
        self.watcher.grade_dispatch.observer = gd.observe_snapshot

        def run_observer(argv, **kwargs):
            # Model the pilot's inventory selection at the subprocess boundary.
            tree = Path(argv[argv.index('--chdir') + 1])
            run_id = argv[argv.index('--run-id') + 1]
            paths = (json.loads(Path(argv[argv.index('--changes') + 1]).read_text())
                     if '--changes' in argv else [path.relative_to(tree).as_posix() for path in host.children(tree)])
            armed = 'candidate/README.md' in paths
            receipts = json.loads((tree / 'EVIDENCE-checklist.json').read_text())['documented_path']
            flagged = armed and not any(row['run_id'] == run_id and row['status'] == 'passed' for row in receipts)
            report = {'status': 'complete', 'run_id': run_id, 'checks_armed': ['template-flow'] if armed else [],
                      'flags': [{'check': 'template-flow'}] if flagged else []}
            return subprocess.CompletedProcess(argv, 0, json.dumps(report))

        with patch.object(gd.subprocess, 'run', side_effect=run_observer) as run:
            self.finish()
        run.assert_called_once()
        directory = self.watcher.directory / 'grade-observations'
        report, = directory.glob('*.json')
        self.assertIn('armed=["template-flow"]', (directory / 'PILOT-LOG.md').read_text())
        self.assertTrue((self.pin_path.parent / 'EVIDENCE-grade-changes.json').is_file())
        return json.loads(report.read_text())

    def test_stale_change_list_holds_template_flow_with_prior_run_receipt(self):
        report = self.finish_with_stale_change_list('prior-run')
        self.assertEqual([{'check': 'template-flow'}], report['flags'])
        self.assertEqual('held', self.state()['phase'])
        self.assertEqual([], self.launches)
        self.assertEqual(['observer-template-flow'], [event['reason'] for event in self.wakes()])

    def test_stale_change_list_template_flow_clears_with_same_run_receipt(self):
        report = self.finish_with_stale_change_list('launch-run')
        self.assertEqual(['template-flow'], report['checks_armed'])
        self.assertEqual([], report['flags'])
        self.assertEqual('submitted', self.state()['phase'])
        self.assertEqual(1, len(self.launches))
        self.assertEqual([], self.wakes())

    def test_enforcing_flag_holds_and_wakes(self):
        self.flags = ['snapshot-clean', 'external-claim', 'template-flow']
        self.finish()
        self.assertEqual([], self.launches)
        self.assertEqual('observer-snapshot-clean+template-flow', self.wakes()[0]['reason'])
        log = self.watcher.directory / 'grade-observations' / 'PILOT-LOG.md'
        self.assertIn('external-claim', log.read_text())
        self.assertEqual(1, len(list(log.parent.glob('*.json'))))

    def test_watch_only_flag_and_issue_allow_grade_at_tripwire(self):
        self.flags = ['external-claim']
        self.issues = [{'check': 'brief-identity', 'error': 'ValueError'}]
        self.pools[1] = {'used_percent': 80, 'mtime': self.time}
        self.allowance['global_daily_cap'] = 25
        self.allowance['points_sub_budget'] = 25
        self.finish()
        self.assertEqual(1, len(self.launches))
        self.assertFalse(self.watcher.state['grades_only'])
        self.assertNotIn('pool', self.state()['attempts'][0])
        self.assertEqual([], self.wakes())

    def test_at_cap_holds_and_wakes(self):
        self.pools[1] = {'used_percent': 80, 'mtime': self.time}
        self.finish()
        self.watcher.poll()
        self.assertEqual(1, len(self.launches))
        self.assertEqual([], self.wakes())

    def test_malformed_spec_wakes_and_corrected_spec_can_launch(self):
        self.follow_on.write_text('{')
        self.finish()
        self.assertEqual([], self.launches)
        self.assertEqual('malformed-follow-on', self.wakes()[0]['reason'])
        self.write_spec()
        self.watcher.poll()
        self.assertEqual(1, len(self.launches))

    def test_missing_spec_wakes(self):
        self.follow_on.unlink()
        self.finish()
        self.assertEqual([], self.launches)
        self.assertEqual('missing-follow-on', self.wakes()[0]['reason'])

    def test_incomplete_status_then_final_ok_reaches_dispatch(self):
        self.finished.touch()
        self.watcher.poll()
        self.assertEqual([], self.launches)
        self.finish()
        self.assertEqual(1, len(self.launches))

    def test_duplicates_restart_and_changed_spec_do_not_launch_again(self):
        self.finish()
        self.spec['grade_effort'] = 'high'
        self.write_spec()
        self.finished.write_text('STATUS OK job=rewritten\n')
        self.watcher = self.create_watcher()
        self.accepted_start()
        self.watcher.poll()
        self.assertEqual(1, len(self.launches))
        self.assertEqual('launched', self.state()['phase'])
        self.assertEqual([], self.wakes())

    def test_dead_launch_retries_on_different_seat_once(self):
        self.finish()
        self.samples.append({'status': 'dead'})
        self.watcher.poll()
        self.watcher.poll()
        self.assertEqual([3, 4], [attempt['seat'] for attempt in self.launches])
        self.assertEqual('dead', self.state()['attempts'][0]['status'])
        self.samples.append({'status': 'dead'})
        self.watcher.poll()
        self.watcher.poll()
        self.assertEqual(2, len(self.launches))
        self.assertEqual('grade-retry-exhausted', self.wakes()[0]['reason'])

    def test_crash_after_claim_wakes_and_never_replays(self):
        self.finish()
        self.state()['phase'] = 'claimed'
        self.watcher.save()
        self.watcher = self.create_watcher()
        self.watcher.poll()
        self.assertEqual(1, len(self.launches))
        self.assertEqual('uncertain', self.state()['phase'])
        self.assertEqual('grade-launch-claim-unconfirmed', self.wakes()[0]['reason'])
        self.assertTrue(any('grade launch uncertain' in x for x in safety_net.inspect(self.watcher.directory, self.time)))

    def test_tampered_staging_holds_before_launch(self):
        self.observer.side_effect = self.tamper_after_observing
        self.finish()
        self.assertEqual([], self.launches)
        self.assertEqual('staging-hash-mismatch', self.wakes()[0]['reason'])

    def test_ambiguous_submission_is_never_retried(self):
        submit = self.launch

        def drop_after_submit(args):
            submit(args)
            raise OSError('transport dropped after submission')

        self.launch = drop_after_submit
        self.finish()
        self.watcher = self.create_watcher()
        self.watcher.poll()
        self.assertEqual(1, len(self.launches))
        self.assertEqual('uncertain', self.state()['phase'])
        self.assertEqual('grade-launch-claim-unconfirmed', self.wakes()[0]['reason'])

    def test_grade_finish_wakes_without_dispatching_again(self):
        root = self.pin_path.parent
        root.mkdir(parents=True)
        (self.job / 'stage-dir.txt').write_text(str(root / ('.codex-rc-' + self.job.name)))
        self.finish()
        self.assertEqual([], self.launches)
        self.assertEqual('grade-finish', self.wakes()[0]['kind'])

    def test_no_free_seat_rechecks_then_launches(self):
        self.config['grade_dispatch']['seats'] = [2]
        self.finish()
        self.assertEqual([], self.launches)
        self.assertEqual('waiting', self.state()['phase'])
        self.config['grade_dispatch']['seats'].append(4)
        self.watcher.poll()
        self.assertEqual([4], [attempt['seat'] for attempt in self.launches])

    def tamper_after_observing(self, *args):
        report = self.observe(*args)
        (self.pin_path.parent / 'candidate' / 'code.py').write_text('changed')
        return report

    def test_conveyor_work_dir_stays_on_existing_wake_path(self):
        self.conveyor_rows = [{'package_id': 'package', 'state': 'accepted',
                               'updated_at': self.time, 'work_dir': str(self.stream),
                               'machine': 'handheld'}]
        self.finish()
        self.assertEqual([], self.launches)
        self.observer.assert_not_called()
        self.assertEqual('build-finish', self.wakes()[0]['kind'])

    def test_history_seeds_without_dispatch(self):
        self.finished.write_text('STATUS OK job=test\n')
        with tempfile.TemporaryDirectory() as state:
            watcher = self.create_watcher(state)
            watcher.poll()
            self.assertEqual({}, watcher.state['grade_dispatch'])
        self.assertEqual([], self.launches)


class ObserverCapabilityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    @patch.object(gd.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0))
    @patch.object(gd.shutil, 'which', return_value='/bin/bwrap')
    def test_probe_unshared(self, which, run):
        self.assertEqual(dict(mode='unshared', bwrap='present', netns='ok'), gd.probe_observer_capability())
        which.assert_called_once_with('bwrap')
        run.assert_called_once_with(
            ['/bin/bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
             '--die-with-parent', '--unshare-net', 'true'], capture_output=True, timeout=3)

    @patch.object(gd.subprocess, 'run')
    @patch.object(gd.shutil, 'which', return_value=None)
    def test_probe_missing_bwrap(self, which, run):
        self.assertEqual(dict(mode='unavailable', bwrap='missing', netns='unknown'), gd.probe_observer_capability())
        which.assert_called_once_with('bwrap')
        run.assert_not_called()

    @patch.object(gd.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1))
    @patch.object(gd.shutil, 'which', return_value='/bin/bwrap')
    def test_probe_failed_netns(self, which, run):
        self.assertEqual(dict(mode='fallback', bwrap='present', netns='failed'), gd.probe_observer_capability())
        which.assert_called_once_with('bwrap')
        run.assert_called_once()

    @patch.object(gd.shutil, 'which', return_value='/bin/bwrap')
    def test_probe_errors_use_fallback(self, _which):
        for error in (OSError('cannot execute bwrap'), subprocess.TimeoutExpired('bwrap', 3)):
            with self.subTest(error=type(error).__name__), patch.object(gd.subprocess, 'run', side_effect=error):
                self.assertEqual(dict(mode='fallback', bwrap='present', netns='failed'),
                                 gd.probe_observer_capability())

    def make_watcher(self, config):
        return SimpleNamespace(config={'grade_dispatch': config, 'sources': []}, directory=self.root,
                               state={'grade_dispatch': {}}, clock=lambda: 123, log=Mock(), save=Mock())

    def test_probe_once_across_two_observations(self):
        watcher = self.make_watcher({})
        capability = dict(mode='unshared', bwrap='present', netns='ok')
        probe = Mock(return_value=capability)
        observer = Mock(return_value={'status': 'complete', 'run_id': 'run'})
        dispatcher = gd.GradeDispatcher(watcher, observer=observer, capability_probe=probe)
        watcher.save.assert_called_once_with()
        dispatcher.rpc = Mock(return_value={'archive': 'fixture'})
        spec = {'package': 'package', 'run_id': 'run'}
        for identity in ('first', 'second'):
            dispatcher.observation({'identity': identity, 'hash': 'spec', 'pin': 'fixture'}, spec)
        probe.assert_called_once_with()
        self.assertEqual(2, observer.call_count)
        self.assertEqual(['unshared', 'unshared'],
                         [call.args[1]['observer_net_mode'] for call in observer.call_args_list])
        record = dict(capability, probed_at=123)
        self.assertEqual(record, watcher.state['grade_dispatch_capability'])
        self.assertEqual({}, watcher.state['grade_dispatch'])
        watcher.log.assert_called_once_with('grade-dispatch-capability', **record)

    def observer_inputs(self):
        (self.root / 'checklist').mkdir()
        pins = {}
        for name in ('checklist/observe.py', 'checklist/rules.json'):
            (self.root / name).write_bytes(b'fixture\n')
            pins[name] = host.sha(b'fixture\n')
        stage = self.root / 'staged'
        stage.mkdir()
        (stage / 'RESULTS.md').write_text('Fixture results\n')
        (stage / host.PIN).write_bytes(host.manifest(stage))
        pin = host.verify(stage)
        snapshot = host.snapshot(dict(staging_root=str(self.root), staging=str(stage), pin=pin))
        config = {'observer_base': str(self.root), 'observer_pins': pins}
        return config, pin, snapshot

    def verify_observer_call(self, run, network_args):
        argv = run.call_args.args[0]
        tree = argv[argv.index('--chdir') + 1]
        run.assert_called_once_with(
            ['bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
             '--die-with-parent', *network_args, '--chdir', tree,
             'python3', '-B', str(self.root / 'checklist/observe.py'), tree, '--run-id', 'run'],
            capture_output=True, check=True, text=True, timeout=30)

    def dispatch_observation(self, mode, netns):
        config, pin, snapshot = self.observer_inputs()
        watcher = self.make_watcher(config)
        dispatcher = gd.GradeDispatcher(watcher, capability_probe=lambda: dict(mode=mode, bwrap='present', netns=netns))
        dispatcher.rpc = Mock(return_value=snapshot)
        row = {'identity': 'job', 'hash': 'spec', 'pin': pin}
        spec = {'package': 'package', 'run_id': 'run'}
        report = {'status': 'complete', 'run_id': 'run'}
        with patch.object(gd.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, json.dumps(report))) as run:
            dispatcher.observation(row, spec)
        dispatcher.rpc.assert_called_once_with(row, 'snapshot', **spec, pin=pin)
        stored = json.loads(Path(row['observation']).read_text())
        return run, report, stored, watcher.log.call_args_list[1:]

    def test_fallback_observation_preserves_sandbox_and_marks_json_and_log(self):
        run, report, stored, logs = self.dispatch_observation('fallback', 'failed')
        self.verify_observer_call(run, [])
        self.assertEqual(dict(report, net_isolation='unavailable-fallback'), stored)
        self.assertEqual(1, len(logs))
        self.assertEqual(('grade-observer-net-fallback',), logs[0].args)
        self.assertEqual(dict(package='package', run_id='run', net_isolation='unavailable-fallback'), logs[0].kwargs)

    def test_unshared_observation_preserves_argv_report_and_log(self):
        run, report, stored, logs = self.dispatch_observation('unshared', 'ok')
        self.verify_observer_call(run, ['--unshare-net'])
        self.assertEqual(report, stored)
        self.assertEqual([], logs)

    def test_direct_observer_defaults_to_unshared(self):
        config, pin, snapshot = self.observer_inputs()
        report = {'status': 'complete', 'run_id': 'run'}
        with patch.object(gd.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, json.dumps(report))) as run:
            self.assertEqual(report, gd.observe_snapshot(self.root, config, 'package', 'run', pin, snapshot['archive']))
        self.verify_observer_call(run, ['--unshare-net'])

    @patch.object(gd.subprocess, 'run')
    def test_unavailable_observer_holds_before_using_snapshot(self, run):
        config = {'observer_net_mode': 'unavailable'}
        with self.assertRaisesRegex(host.Hold, '^observer-unavailable$'):
            gd.observe_snapshot(self.root, config, 'package', 'run', 'unused', 'not an archive')
        run.assert_not_called()


class GradeHostTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.args = {'home': str(self.home), 'staging_root': str(self.home / 'grades'), 'seats': [3, 6]}
        self.driver, self.jobs = host.seat_paths(self.args, 3)
        self.driver.parent.mkdir(parents=True)
        self.driver.touch(mode=0o700)
        self.jobs.mkdir()

    def test_default_inventory_requires_nonempty_candidate_and_accepts_landing(self):
        stream = self.home / 'stream'
        candidate = stream / 'candidate'
        candidate.mkdir(parents=True)
        (stream / 'grade-brief.md').write_text('grade')
        (stream / 'LANDING.md').write_text('landing packet')
        root = self.home / 'grades' / 'package'
        args = dict(self.args, stream=str(stream), staging=str(root), brief='grade-brief.md')
        with self.assertRaisesRegex(host.Hold, 'grade-input-inventory-missing'):
            host.stage(args)
        self.assertFalse(root.exists())
        (candidate / 'code.py').write_text('candidate')
        result = host.stage(args)
        self.assertEqual(result['pin'], host.verify(root))

    def test_pinned_stage_without_results_is_held(self):
        root = self.home / 'grades' / 'package'
        (root / 'candidate').mkdir(parents=True)
        (root / 'candidate' / 'code.py').write_text('candidate')
        (root / 'grade-brief.md').write_text('grade')
        (root / host.PIN).write_bytes(host.manifest(root))
        args = dict(self.args, staging=str(root), brief='grade-brief.md', pin=host.verify(root))
        with self.assertRaisesRegex(host.Hold, 'grade-input-inventory-missing'):
            host.stage(args)

    def test_only_executable_per_seat_driver_and_unlocked_root_qualify(self):
        self.assertEqual(3, host.free_seat(self.args)['seat'])
        with (self.jobs / '.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertIsNone(host.free_seat(self.args)['seat'])

    def test_dead_driver_preserves_own_stage_without_removing_other_inputs(self):
        root = self.home / 'grades' / 'package'
        root.mkdir(parents=True)
        brief = root / 'grade-brief.md'
        brief.write_text('independent grade')
        (root / host.PIN).write_bytes(host.manifest(root))
        args = dict(self.args, staging=str(root), brief=brief.name, unit='lane-grade-' + '0' * 32 + '-1',
                    model='gpt-6.2-sol', effort='medium', seat=3, pin=host.verify(root))
        receipt = host.receipt_path(args)
        receipt.parent.mkdir()
        job = self.jobs / '20261117-180000-234'
        job.mkdir()
        driver_stage = root / ('.codex-rc-' + job.name)
        (job / 'stage-dir.txt').write_text(str(driver_stage))
        with patch('subprocess.Popen') as popen:
            popen.return_value.pid = 234
            popen.return_value.wait.return_value = 5
            host.run_grade(args)
            self.assertEqual(['--sandbox', 'danger-full-access'], popen.call_args.args[0][-2:])
        driver_stage.mkdir()
        (driver_stage / 'brief.txt').write_text('independent grade')
        with patch.object(host, 'user_command', return_value=subprocess.CompletedProcess([], 0, 'inactive\n')):
            self.assertEqual('dead', host.probe(args)['status'])
        self.assertEqual(args['pin'], host.verify(root))
        self.assertTrue((receipt.with_suffix('.stage') / 'brief.txt').exists())

    def test_submission_uses_exact_systemd_unit_and_grade_worker(self):
        root = self.home / 'grades' / 'package'
        root.mkdir(parents=True)
        brief = root / 'grade-brief.md'
        brief.write_text('independent grade')
        (root / host.PIN).write_bytes(host.manifest(root))
        unit = 'lane-grade-' + 'b' * 32 + '-1'
        args = dict(self.args, staging=str(root), brief=brief.name, unit=unit, helper='worker source',
                    model='gpt-6.2-sol', effort='medium', seat=3, pin=host.verify(root))
        with patch.object(host, 'user_command', return_value=subprocess.CompletedProcess([], 0)) as command:
            self.assertEqual({'status': 'submitted'}, host.launch(args))
        argv = command.call_args.args
        self.assertEqual(('systemd-run', '--user'), argv[:2])
        self.assertIn('--unit=' + unit, argv)
        self.assertEqual(('python3', '-c', 'worker source', 'worker'), argv[-5:-1])
        self.assertEqual(3, json.loads(argv[-1])['seat'])
