"""Offline regressions for grade sandbox, staging, and budget admission."""

from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import grade_dispatcher as dispatcher
import grade_host as host


class GradeSandboxTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.grades = self.root / 'grades'
        self.stage = self.grades / 'package'
        self.stream = self.root / 'stream'
        self.brief = 'grade-brief.md'
        self.contents = {
            self.brief: 'Independent grade',
            'candidate/code.py': 'current build',
            'RESULTS.md': 'build results',
        }
        self.write_files(self.stream, self.contents)
        self.input_map = {'candidate': 'candidate', 'RESULTS.md': 'RESULTS.md'}
        self.stage_args = dict(staging_root=str(self.grades), staging=str(self.stage),
                               brief=self.brief, stream=str(self.stream), inputs=self.input_map)
        self.follow_on = {
            'package': 'package', 'builder_seat': 2, 'grade_model': 'gpt-6.2-sol',
            'grade_effort': 'medium', 'grade_staging_dir': str(self.stage),
            'grade_brief_path': str(self.stage / self.brief), 'grade_inputs': self.input_map,
            'landing_instruction': 'Five lands after acceptance.',
        }
        self.now = datetime(2026, 11, 19, 23, 55, tzinfo=ZoneInfo('America/New_York'))
        self.pool = {'used_percent': 62, 'mtime': self.now.timestamp()}
        self.allowance = {'date': self.now.date().isoformat(), 'day_start_used': 60,
                          'global_daily_cap': 20, 'points_sub_budget': 20}
        builder = {'id': 'builder', 'host': 'builder', 'grade_builder_seat': 2, 'path': '/jobs'}
        watcher = SimpleNamespace(
            config={'sources': [builder], 'pools': [{'kind': 'pool'}], 'allowance': {'kind': 'allowance'},
                    'grade_dispatch': {'staging_root': str(self.grades), 'home': str(self.root),
                                       'seats': [2, 3]}},
            directory=self.root, state={'seen': {}, 'pending': {}, 'grades_only': False},
            clock=lambda: self.now.timestamp(), reader=self.read_budget, save=Mock(), log=Mock(),
        )
        self.dispatcher = dispatcher.GradeDispatcher(
            watcher, capability_probe=lambda: {'mode': 'unshared'},
            observer=lambda *args: {'status': 'complete', 'run_id': args[3]},
        )
        self.row = {'event': {'source': 'builder', 'version': 1, 'path': '/jobs/test/status.txt'},
                    'phase': 'new', 'identity': 'job', 'attempts': []}
        self.dispatcher.jobs['job'] = self.row
        self.dispatcher.rpc = Mock(side_effect=self.rpc)
        self.launch_args = []
        self.worker_argv = []

    def write_files(self, root, contents):
        for name, value in contents.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value)

    def read_budget(self, spec):
        return self.pool if spec['kind'] == 'pool' else self.allowance

    def rpc(self, row, operation, *, target_host=None, **args):
        args.update(staging_root=str(self.grades), home=str(self.root))
        if operation == 'discover_many':
            return {'jobs': {'job': self.found()}}
        if operation == 'free_seat':
            return {'seat': 3}
        if operation == 'launch':
            self.launch_args.append(args)
            receipt = host.receipt_path(args)
            receipt.parent.mkdir(exist_ok=True)
            with patch.object(host.subprocess, 'Popen') as popen:
                popen.return_value.pid = 1234
                popen.return_value.wait.return_value = 0
                host.run_grade(json.loads(json.dumps(args)))
            self.worker_argv.append(popen.call_args.args[0])
            return {'status': 'submitted'}
        return getattr(host, operation)(args)

    def found(self):
        return {'raw': json.dumps(self.follow_on), 'stream': str(self.stream), 'successful': True}

    def parse(self):
        return dispatcher.parse_spec(self.found()['raw'], 2, str(self.grades))

    def dispatch(self):
        self.dispatcher.process(self.row, self.found(), [])

    def test_workspace_write_follow_on_reaches_worker_argv(self):
        self.follow_on['sandbox'] = 'workspace-write'
        self.dispatch()
        self.assertEqual('submitted', self.row['phase'])
        self.assertEqual('workspace-write', self.row['attempts'][0].get('sandbox'))
        self.assertEqual('workspace-write', self.launch_args[0].get('sandbox'))
        self.assertEqual(['--sandbox', 'workspace-write'], self.worker_argv[0][-2:])

    def test_unsupported_follow_on_is_refused_before_staging_or_launch(self):
        self.follow_on['sandbox'] = 'unrestricted'
        with self.assertRaisesRegex(host.Hold, '^unsupported-grade-sandbox$'):
            self.parse()
        for value in ('unrestricted', None, [], 7):
            with self.subTest(value=value):
                self.follow_on['sandbox'] = value
                with self.assertRaisesRegex(host.Hold, '^unsupported-grade-sandbox$'):
                    self.parse()
                with self.assertRaisesRegex(host.Hold, '^unsupported-grade-sandbox$'):
                    self.dispatch()
                self.dispatcher.rpc.assert_not_called()
                self.assertEqual([], self.row['attempts'])
                self.assertFalse(self.stage.exists())

    def test_missing_sandbox_preserves_legacy_default(self):
        self.dispatch()
        self.assertEqual(['--sandbox', 'danger-full-access'], self.worker_argv[0][-2:])

    def test_worker_refuses_unsupported_sandbox_and_reports_reason(self):
        self.write_files(self.stage, self.contents)
        (self.stage / host.PIN).write_bytes(host.manifest(self.stage))
        args = dict(self.stage_args, home=str(self.root), unit='lane-grade-' + 'a' * 32 + '-1',
                    pin=host.verify(self.stage), model='gpt-6.2-sol', effort='medium',
                    seat=3, sandbox='invalid')
        receipt = host.receipt_path(args)
        receipt.parent.mkdir()
        with patch.object(host.subprocess, 'Popen') as popen:
            popen.return_value.pid = 1234
            popen.return_value.wait.return_value = 0
            with self.assertRaisesRegex(host.Hold, '^unsupported-grade-sandbox$'):
                host.run_grade(args)
            popen.assert_not_called()
        with patch.object(host, 'user_command', side_effect=OSError('unit already collected')):
            self.assertEqual({'status': 'unsupported-grade-sandbox'}, host.probe(args))

    def test_preplaced_stage_missing_named_input_is_refused(self):
        self.write_files(self.stage, self.contents)
        args = dict(self.stage_args, inputs=dict(self.input_map, **{'extra.txt': 'extra.txt'}))
        (self.stream / 'extra.txt').write_text('companion input')
        with self.assertRaisesRegex(host.Hold, '^grade-input-inventory-missing$'):
            host.stage(args)
        self.assertFalse((self.stage / host.PIN).exists())

    def test_pinned_preplaced_stage_with_stale_candidate_is_refused(self):
        self.write_files(self.stage, dict(self.contents, **{'candidate/code.py': 'old build'}))
        (self.stage / host.PIN).write_bytes(host.manifest(self.stage))
        pin = host.verify(self.stage)
        with self.assertRaisesRegex(host.Hold, '^staging-hash-mismatch$'):
            host.stage(dict(self.stage_args, pin=pin))
        self.assertEqual(pin, host.verify(self.stage))

    def test_preplaced_stage_is_bound_to_sidecar(self):
        self.write_files(self.stage, self.contents)
        (self.stream / 'grade-inputs.json').write_text(
            json.dumps(dict(self.input_map, **{'extra.txt': 'extra.txt'})))
        with self.assertRaisesRegex(host.Hold, '^grade-input-inventory-missing$'):
            host.stage(dict(self.stage_args, inputs=None))
        self.assertFalse((self.stage / host.PIN).exists())

    def test_interrupted_partial_stage_cannot_be_pinned(self):
        self.write_files(self.stage, self.contents)
        (self.stream / 'candidate' / 'second.py').write_text('not copied before interruption')
        with self.assertRaisesRegex(host.Hold, '^staging-hash-mismatch$'):
            host.stage(self.stage_args)
        self.assertFalse((self.stage / host.PIN).exists())

    def test_interrupted_publication_is_held_even_after_all_input_bytes_arrive(self):
        self.write_files(self.stage, {self.brief: self.contents[self.brief]})
        # Lose the publisher at pin installation, after the stub received the inputs.
        real_open = Path.open

        def fail_old_pin(path, *args, **kwargs):
            if path == self.stage / host.PIN and args and args[0] == 'xb':
                raise OSError('publisher stopped')
            return real_open(path, *args, **kwargs)

        with (patch.object(host.os, 'link', side_effect=OSError('publisher stopped')),
              patch.object(Path, 'open', fail_old_pin)):
            with self.assertRaisesRegex(OSError, 'publisher stopped'):
                host.stage(self.stage_args)
        self.assertEqual(self.contents['candidate/code.py'],
                         (self.stage / 'candidate' / 'code.py').read_text())
        with self.assertRaisesRegex(host.Hold, '^grade-staging-already-populated$'):
            host.stage(self.stage_args)
        self.assertFalse((self.stage / host.PIN).exists())

    def test_baseline_alone_is_not_candidate_inventory(self):
        self.write_files(self.stream, {'baseline/code.py': 'prior source'})
        args = dict(self.stage_args, inputs={'baseline': 'baseline', 'RESULTS.md': 'RESULTS.md'})
        with self.assertRaisesRegex(host.Hold, '^grade-input-inventory-missing$'):
            host.stage(args)
        self.assertFalse((self.stage / host.PIN).exists())

    def test_daily_cap_recovers_on_new_allowance_day_with_same_follow_on(self):
        self.pool['used_percent'] = 80
        self.allowance['date'] = (self.now - timedelta(days=1)).date().isoformat()
        with patch.object(self.dispatcher.watcher, 'reader', wraps=self.read_budget) as reader:
            self.dispatcher.drain([])
            reader.assert_not_called()
        self.assertEqual('submitted', self.row['phase'])
        self.assertEqual(1, len(self.launch_args))

    def test_temporary_pool_failure_recovers_without_follow_on_edit(self):
        watcher = self.dispatcher.watcher
        with patch.object(watcher, 'reader', side_effect=OSError('pool unavailable')) as reader:
            self.dispatcher.drain([])
            reader.assert_not_called()
        self.assertEqual('submitted', self.row['phase'])
        self.assertEqual(1, len(self.launch_args))

    def test_brief_only_builder_stub_yields_to_complete_alternate(self):
        alternate = self.root / 'alternate-grades'
        alt_stage = alternate / 'package'
        self.write_files(self.stage, {self.brief: self.contents[self.brief]})
        self.write_files(alt_stage, self.contents)
        (alt_stage / host.PIN).write_bytes(host.manifest(alt_stage))
        self.dispatcher.grade_hosts['alternate'] = {}

        def probe(row, operation, *, target_host, **args):
            root = alternate if target_host == 'alternate' else self.grades
            return host.staging_probe(dict(args, staging_root=str(root), staging=str(root / 'package')))

        self.dispatcher.rpc = Mock(side_effect=probe)
        self.assertEqual(('alternate', host.verify(alt_stage)),
                         self.dispatcher.resolve_grade_host(self.row, self.parse(), 'builder'))

    def test_previous_day_pool_reading_is_refused(self):
        self.pool['mtime'] = (self.now - timedelta(days=1)).timestamp()
        self.dispatch()
        self.assertEqual('submitted', self.row['phase'])
        self.assertEqual(1, len(self.launch_args))

    def test_pool_reading_without_sample_day_is_refused(self):
        del self.pool['mtime']
        self.dispatch()
        self.assertEqual('submitted', self.row['phase'])
        self.assertEqual(1, len(self.launch_args))


if __name__ == '__main__':
    unittest.main()
