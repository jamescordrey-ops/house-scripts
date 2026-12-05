import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import grade_host as host


class PregradeSuiteHostTests(unittest.TestCase):
    def setUp(self):
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.staging_root = scratch / 'grades'
        self.stage = self.staging_root / 'grade'
        self.runtime = scratch / 'runtime'
        self.runtime.mkdir()
        self.enterContext(patch.dict(os.environ, RUNTIME_DIRECTORY=str(self.runtime)))
        self.pair = {'baseline': 'baseline/tree', 'candidate': 'src/tree'}
        for path in self.pair.values():
            (self.stage / path / 'tests').mkdir(parents=True)
            (self.stage / path / 'tests/test_sample.py').write_text(
                'import unittest\nclass Sample(unittest.TestCase):\n'
                '    def test_case(self):\n        self.assertTrue(True)\n')
        self.args = dict(staging_root=str(self.staging_root), staging=str(self.stage),
                         pregrade_suite={'pairs': [self.pair]}, helper='trusted worker fixture',
                         unit='lane-grade-' + 'a' * 32 + '-1')
        self.claim(1)

    def claim(self, count):
        data = {self.pair['candidate']: {'candidate': {'run': count}}}
        (self.stage / 'RESULTS.md').write_text('\x60\x60\x60suite-counts\n' +
                                             json.dumps(data) + '\n\x60\x60\x60\n')
        pin = host.manifest(self.stage)
        (self.stage / host.PIN).write_bytes(pin)
        self.args['pin'] = host.sha(pin)

    def receipt(self):
        return host.suite_request(self.stage, self.args['pregrade_suite'])[1]

    def completed(self, *command, code=0, stdout=''):
        return subprocess.CompletedProcess(command, code, stdout=stdout)

    def start(self, command):
        self.assertEqual(host.pregrade_suite(self.args), {'state': 'pending'})
        argv = command.call_args.args
        self.assertEqual(argv[0], 'systemd-run')
        self.assertIn('--property=RuntimeMaxSec=900', argv)
        self.assertTrue(any(arg.startswith('--property=RuntimeDirectory=') for arg in argv))
        self.assertEqual(argv[-2], 'suite-worker')
        return json.loads(argv[-1])

    def test_unarmed_launch_starts_only_grade_service(self):
        args = dict(self.args)
        del args['pregrade_suite']
        with patch.object(host, 'user_command', side_effect=self.completed) as command:
            self.assertEqual(host.launch(args), {'status': 'submitted'})
        self.assertEqual(command.call_count, 1)
        self.assertEqual(command.call_args.args[-2], 'worker')
        self.assertFalse(self.receipt().parent.exists())

    def test_wait_pass_launch_and_reuse(self):
        before = host.manifest(self.stage)
        with patch.object(host, 'user_command',
                          side_effect=lambda *argv: self.completed(*argv, stdout='active')) as command:
            with self.assertRaisesRegex(host.Hold, '^suite-unavailable$'):
                host.launch(dict(self.args))
            command.assert_not_called()
            payload = self.start(command)
            self.assertEqual(host.pregrade_suite(self.args), {'state': 'pending'})
            self.assertEqual(command.call_args.args[0], 'systemctl')
            with patch.object(host, 'paired_suites', return_value={'src/tree': 1}) as run:
                host.run_suite_worker(payload)
            run.assert_called_once()
            self.assertEqual(host.pregrade_suite(self.args), {'state': 'pass'})
            self.assertEqual(command.call_count, 2)
            self.assertEqual(host.launch(dict(self.args)), {'status': 'submitted'})
            self.assertEqual(command.call_args.args[-2], 'worker')
        self.assertEqual(self.receipt().parent.parent, self.staging_root)
        self.assertEqual(host.manifest(self.stage), before)
        self.assertEqual(host.verify(self.stage, self.args['pin']), self.args['pin'])
        self.assertEqual(list(self.runtime.iterdir()), [])

    def test_redeclaration_starts_new_unit(self):
        with patch.object(host, 'user_command', side_effect=self.completed) as command:
            first = self.start(command)
            with patch.object(host, 'paired_suites', return_value={'src/tree': 1}):
                host.run_suite_worker(first)
            self.pair['start_dir'] = 'tests'
            second = self.start(command)
        self.assertNotEqual(first['key'], second['key'])

    def test_pass_receipt_rechecks_claim_against_measured_run(self):
        with patch.object(host, 'user_command', side_effect=self.completed) as command:
            payload = self.start(command)
            with patch.object(host, 'paired_suites', return_value={'src/tree': 1}):
                host.run_suite_worker(payload)
            receipt = self.receipt()
            self.claim(2)
            with self.assertRaisesRegex(host.Hold, 'results-suite-count-discrepancy: src/tree'):
                host.pregrade_suite(self.args)
            with self.assertRaisesRegex(host.Hold, 'results-suite-count-discrepancy: src/tree'):
                host.launch(dict(self.args))
            self.assertEqual(receipt, self.receipt())
            self.claim(1)
            self.assertEqual(host.pregrade_suite(self.args), {'state': 'pass'})
        command.assert_called_once()

    def test_bad_initial_claim_can_be_corrected_without_rerunning_suites(self):
        self.claim(2)
        with patch.object(host, 'user_command', side_effect=self.completed) as command:
            payload = self.start(command)
            with patch.object(host, 'paired_suites', return_value={'src/tree': 1}):
                host.run_suite_worker(payload)
            with self.assertRaisesRegex(host.Hold, '^results-suite-count-discrepancy'):
                host.pregrade_suite(self.args)
            self.claim(1)
            self.assertEqual(host.pregrade_suite(self.args), {'state': 'pass'})
        command.assert_called_once()

    def test_named_suite_refusals_survive_the_receipt(self):
        cases = {
            'suite-new-failure': {'failures': ['a.Test.test_case']},
            'suite-new-error': {'errors': ['a.Test.test_case']},
            'suite-new-skip': {'skips': ['a.Test.test_case']},
            'suite-test-missing': {'ids': [], 'run': 0},
            'suite-count-mismatch': {'run': 2},
        }
        baseline = dict(run=1, ids=['a.Test.test_case'], failures=[], errors=[], skips=[])
        for reason, mutation in cases.items():
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(host.Hold, '^' + reason) as raised:
                    host.compare_suites(baseline, dict(baseline, **mutation))
                if reason != 'suite-count-mismatch':
                    self.assertIn('a.Test.test_case', str(raised.exception))
                with patch.object(host, 'user_command', side_effect=self.completed) as command:
                    payload = self.start(command)
                    with patch.object(host, 'paired_suites', side_effect=raised.exception):
                        host.run_suite_worker(payload)
                    self.assertEqual(host.respond('pregrade_suite', self.args),
                                     {'error': str(raised.exception)})
                command.assert_called_once()
                self.receipt().unlink()

    def test_submission_failure_is_unavailable(self):
        with patch.object(host, 'user_command',
                          side_effect=lambda *argv: self.completed(*argv, code=1)) as command:
            for _ in range(2):
                self.assertEqual(host.respond('pregrade_suite', self.args),
                                 {'error': 'suite-unavailable'})
        command.assert_called_once()

    def test_dead_unit_and_passed_deadline_are_unavailable(self):
        for expired in (False, True):
            with self.subTest(expired=expired):
                with patch.object(host, 'user_command',
                                  side_effect=lambda *argv: self.completed(*argv, stdout='inactive')) as command:
                    self.start(command)
                    receipt = self.receipt()
                    if expired:
                        record = host.suite_receipt(receipt)
                        record['deadline'] = time.time() - 1
                        host.write_suite_receipt(receipt, record)
                    self.assertEqual(host.respond('pregrade_suite', self.args),
                                     {'error': 'suite-unavailable'})
                self.assertEqual(command.call_count, 1 if expired else 2)
                receipt.unlink()

    def test_sandboxed_pair_preserves_layout_and_uses_fresh_homes(self):
        bwrap = shutil.which('bwrap')
        mode = host.probe_observer_capability(bwrap)['mode']
        if mode == 'unavailable':
            self.skipTest('bubblewrap unavailable')
        scratch = self.runtime / 'scratch'
        scratch.mkdir()
        original = self.stage / self.pair['baseline'] / 'tests/test_sample.py'
        trial = self.stage / self.pair['candidate'] / 'tests/test_sample.py'
        # Only the candidate uses these assertions. A failure cannot be
        # masked by both versions failing the same assertion.
        trial.write_text(original.read_text().replace(
            '        self.assertTrue(True)\n',
            f"""        import os
        from pathlib import Path
        self.assertEqual(Path.cwd(), Path('/work/grade/src/tree'))
        self.assertEqual(os.environ['HOME'], '/work/home')
        self.assertTrue(Path('../../baseline/tree/tests/test_sample.py').is_file())
        self.assertFalse(Path('/run/user').exists())
        self.assertFalse(Path('/work/baseline-marker').exists())
        for forbidden in ({str(self.stage / 'no-write')!r}, '/outside-scratch'):
            with self.assertRaises(OSError):
                Path(forbidden).touch()
        Path(os.environ['TMPDIR'], 'allowed').touch()
"""))
        original.write_text(original.read_text().replace(
            '        self.assertTrue(True)\n',
            '        from pathlib import Path\n        Path("/work/baseline-marker").touch()\n'))
        self.claim(1)
        pairs, _ = host.suite_request(self.stage, self.args['pregrade_suite'])
        result = host.paired_suites(self.stage, self.args['pin'], pairs, scratch, time.time() + 15)
        self.assertEqual(result, {'src/tree': 1})
        self.assertEqual(list(scratch.iterdir()), [])
        self.assertEqual(host.verify(self.stage), self.args['pin'])
