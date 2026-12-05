"""Offline watcher admission, recovery and driver handoff checks."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import grade_dispatcher as dispatch
import grade_host as host


class WatcherAdmissionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.stream = self.root / 'package'
        self.staging = self.root / 'grades' / 'package'
        self.build_source = dict(id='builder', host='handheld-ts', path=str(self.root / 'jobs'),
                                 grade_builder_seat=2)
        self.authority = dict(id='conveyor', kind='conveyor', host='thinkcentre-ts')
        self.watcher = SimpleNamespace(
            config=dict(sources=[self.build_source, self.authority], grade_dispatch=dict(
                home=str(self.root), staging_root=str(self.staging.parent), seats=[2, 3])),
            state=dict(seen={}, pending={}, grades_only=False), directory=self.root,
            save=Mock(), log=Mock(), clock=lambda: 100, reader=Mock(),
        )
        self.requests, self.responses = [], []
        self.dispatcher = dispatch.GradeDispatcher(
            self.watcher, remote=self.remote, capability_probe=lambda: {'mode': 'unshared'})
        self.dispatcher.observation = Mock(side_effect=lambda row, spec: row.update(observation='current'))
        self.dispatcher.resolve_grade_host = Mock(return_value=('handheld-ts', None))
        self.dispatcher.rpc = Mock(side_effect=self.rpc)
        self.row = dict(event=dict(source='builder', path=str(self.root / 'jobs' / 'build-1' / 'status.txt'),
                                   version=1, kind='build-finish'),
                        identity='build-1', phase='new', attempts=[])
        self.dispatcher.jobs[self.row['identity']] = self.row
        self.record = dict(package_id='package', machine='handheld', driver='external',
                           grade_follows=True, work_dir=str(self.stream))
        raw = dict(package='package', builder_seat=2, grade_model='gpt-6.2-sol',
                   grade_effort='medium', grade_staging_dir=str(self.staging),
                   grade_brief_path=str(self.staging / 'grade-brief.md'),
                   landing_instruction='Five lands after acceptance.')
        self.found = dict(successful=True, stream=str(self.stream), raw=json.dumps(raw))

    def response(self, allow, reason, *, mapped=True, enrolled=True, returning=False):
        self.responses.append(dict(allow=allow, reason=reason, mapped=mapped, enrolled=enrolled,
                                   returning=returning, version=1))

    def remote(self, source, program):
        self.assertEqual(self.authority, source)

        def trusted_command(argv, *, input, **unused):
            self.assertEqual([dispatch.CONVEYOR_HELPER, 'admission'], argv[1:])
            self.requests.append(json.loads(input))
            response = self.responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(response))

        with patch.object(subprocess, 'run', side_effect=trusted_command), redirect_stdout(io.StringIO()) as out:
            exec(program, {})
        return out.getvalue()

    def rpc(self, row, operation, **args):
        replies = {
            'discover_many': {'jobs': {self.row['identity']: self.found}},
            'stage': {'pin': 'stage-hash'},
            'free_seat': {'seat': 3},
            'launch': {'status': 'submitted'},
        }
        return replies[operation]

    def test_stale_watcher_route_is_held_before_staging(self):
        self.response(False, 'not-owner')
        self.dispatcher.drain([self.record])
        self.assertEqual(('held', 'conveyor-admission-not-owner'), (self.row['phase'], self.row['reason']))
        self.assertEqual(['discover_many'], [call.args[1] for call in self.dispatcher.rpc.call_args_list])
        self.assertEqual([], self.row['attempts'])
        self.assertEqual('watcher', self.requests[0]['route'])
        self.assertEqual('build-1', self.requests[0]['attempt'])
        self.assertEqual(str(Path(self.row['event']['path']).parent), self.requests[0]['job_dir'])

    def test_unknown_ownership_or_inconsistent_authority_denies(self):
        for response in (OSError('remote unavailable'), {}, {'allow': True}):
            with self.subTest(response=response):
                self.responses.append(response)
                with self.assertRaisesRegex(host.Hold, '^conveyor-admission-ownership-unavailable$'):
                    self.dispatcher.process(self.row, self.found, [self.record])
        self.response(True, 'not-registered', mapped=False, enrolled=False)
        with self.assertRaisesRegex(host.Hold, '^conveyor-admission-identity-mismatch$'):
            self.dispatcher.process(self.row, self.found, [self.record])
        self.dispatcher.rpc.assert_not_called()

    def test_positively_unenrolled_mapping_keeps_ordinary_wake(self):
        self.response(True, 'not-enrolled', enrolled=False)
        del self.found['raw']
        self.dispatcher.process(self.row, self.found, [self.record])
        self.assertEqual(('skipped', 'build-finish'), (self.row['phase'], self.row['wake_ordinary']))
        self.dispatcher.rpc.assert_not_called()

    def test_returning_owner_rechecks_selected_host_seat_and_unit(self):
        self.response(True, 'returning-owner', returning=True)
        self.response(True, 'returning-owner', returning=True)
        self.dispatcher.process(self.row, self.found, [self.record])
        self.assertEqual('submitted', self.row['phase'])
        self.assertEqual(['watcher', 'host'], [request['scope'] for request in self.requests])
        launch = self.dispatcher.rpc.call_args
        self.assertEqual('launch', launch.args[1])
        self.assertIs(launch.kwargs['dispatch_mapped'], True)
        self.assertNotIn('dispatch_token', launch.kwargs)
        self.assertNotIn('token', self.requests[1])
        self.assertEqual(('handheld', 3, launch.kwargs['unit'] + '.service'),
                         tuple(self.requests[1][key] for key in ('host', 'seat', 'unit')))
        self.assertEqual(str(self.staging), self.requests[1]['work_dir'])

    def test_owner_changes_before_submission(self):
        self.response(True, 'returning-owner', returning=True)
        self.response(False, 'not-owner')
        self.dispatcher.drain([self.record])
        self.assertEqual('conveyor-admission-not-owner', self.row['reason'])
        self.assertEqual([], self.row['attempts'])
        self.assertNotIn('launch', [call.args[1] for call in self.dispatcher.rpc.call_args_list])

    def test_returning_owner_holds_alternate_host_before_staging(self):
        self.dispatcher.resolve_grade_host.return_value = ('pclinux-ts', 'alternate-pin')
        self.response(True, 'returning-owner', returning=True)
        self.dispatcher.drain([self.record])
        self.assertEqual('conveyor-admission-grade-host-mismatch', self.row['reason'])
        self.assertEqual(['discover_many'], [call.args[1] for call in self.dispatcher.rpc.call_args_list])
        self.assertEqual([], self.row['attempts'])

    def test_legacy_hold_reenters_after_existing_submission_is_reconciled(self):
        self.row.update(phase='held', reason='daily-cap', pin='stage-hash', observation='current',
                        hash=host.sha(self.found['raw'].encode()))
        submitted = dict(identity='existing', phase='submitted',
                         attempts=[{'status': 'submitted', 'host': 'handheld-ts'}])
        self.dispatcher.jobs['existing'] = submitted
        self.dispatcher.probe = Mock()
        self.dispatcher.drain([])
        self.dispatcher.probe.assert_called_once_with(submitted)
        self.assertEqual('held', self.row['phase'])
        self.assertEqual(['discover_many'], [call.args[1] for call in self.dispatcher.rpc.call_args_list])

        self.dispatcher.probe.side_effect = lambda row: row.update(phase='launched', board_recorded=True)
        self.response(True, 'not-registered', mapped=False, enrolled=False)
        self.dispatcher.drain([])
        self.assertEqual('submitted', self.row['phase'])
        self.assertEqual(1, sum(call.args[1] == 'launch' for call in self.dispatcher.rpc.call_args_list))
        self.assertNotIn('pool', self.row['attempts'][0])
        self.watcher.reader.assert_not_called()


class HostTokenTests(unittest.TestCase):
    def test_mapped_launch_carries_token_to_driver(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            staging_root = home / 'grades'
            stage = staging_root / 'package'
            stage.mkdir(parents=True)
            (stage / 'grade-brief.md').write_text('Grade brief\n')
            (stage / host.PIN).write_bytes(host.manifest(stage))
            token = 'a' * 32
            unit = 'lane-grade-' + '1' * 32 + '-1'
            args = dict(home=directory, staging_root=str(staging_root), staging=str(stage),
                        brief='grade-brief.md', model='gpt-6.2-sol', effort='medium',
                        pin=host.verify(stage), unit=unit, seat=3,
                        dispatch_mapped=True, dispatch_token=token, helper='fixture-worker')

            def submit(*argv):
                self.assertEqual('fixture-worker', argv[-3])
                self.assertEqual('worker', argv[-2])
                host.run_grade(json.loads(argv[-1]))
                return subprocess.CompletedProcess(argv, 0)

            with (patch.object(host, 'user_command', side_effect=submit) as command,
                  patch.object(host.subprocess, 'Popen') as launch):
                launch.return_value.pid = 42
                launch.return_value.wait.return_value = 0
                self.assertEqual({'status': 'submitted'}, host.launch(args))
            command.assert_called_once()
            launch.assert_called_once()
            environment = launch.call_args.kwargs['env']
            self.assertEqual(token, environment['WINDMILL_DISPATCH_TOKEN'])
            self.assertEqual('watcher', environment['WINDMILL_DISPATCH_ROUTE'])
            self.assertEqual(unit + '.service', environment['WINDMILL_DISPATCH_UNIT'])
            self.assertEqual(dispatch.TRIGGERS_ADMISSION_VERSION, host.TRIGGERS_ADMISSION_VERSION)


if __name__ == '__main__':
    unittest.main()
