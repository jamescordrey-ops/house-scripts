from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

import dispatch
import process_control


def write_json(path, data):
    path.write_text(json.dumps(data), encoding='utf-8')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


class ProcessControlTests(unittest.TestCase):
    PID = 12345
    NOW = 10_000
    PROXY = 'http://synthetic-proxy.invalid:8080'

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(folder)
        self.state = self.root / 'state'
        self.state.mkdir()
        self.watcher = self.root / 'watcher'
        self.script = str(self.watcher / 'lane_watcher.py').encode()
        self.owned_cmdline = b'\0'.join((b'python3', self.script, b'--follow',
                                         b'--state-dir', os.fsencode(self.state), b''))
        self.process_record = self.state / 'process.json'
        write_json(self.process_record, {'pid': self.PID})
        self.cmdline = self.enterContext(patch.object(
            Path, 'read_bytes', autospec=True, return_value=self.owned_cmdline))
        self.enterContext(patch.object(process_control, 'start_time', return_value=None))
        self.effects = Mock()
        self.kill = self.enterContext(patch.object(process_control.os, 'kill', self.effects.kill))
        self.sleep = self.enterContext(patch.object(process_control.time, 'sleep', self.effects.sleep))
        self.launch = self.enterContext(patch.object(process_control.subprocess, 'Popen', self.effects.launch))
        self.enterContext(patch.object(process_control.time, 'time', return_value=self.NOW))
        self.enterContext(patch.dict(process_control.os.environ, {
            'LANE_WATCH_STATE': str(self.state),
            'LANE_WATCH_DIR': str(self.watcher),
            'TUNNEL_PROXY': self.PROXY,
            'HTTPS_PROXY': 'http://fallback-proxy.invalid:8080',
        }))
        self.keepalive = self.state / 'keepalive.json'
        self.fingerprint = hashlib.sha256(self.PROXY.encode()).hexdigest()

    def run_mode(self, mode):
        with patch.object(sys, 'argv', ['process_control.py', mode]):
            process_control.main()

    def seed_keepalive(self, age, fingerprint):
        write_json(self.state / 'heartbeat.json', {'time': self.NOW - age})
        write_json(self.keepalive, {'fingerprint': fingerprint, 'time': self.NOW - age})

    def assert_keepalive_record(self):
        self.assertEqual({'fingerprint': self.fingerprint, 'time': self.NOW},
                         read_json(self.keepalive))

    def test_owned_pid_requires_exact_nul_separated_arguments(self):
        self.assertEqual(self.PID, process_control.owned_pid(self.state, self.watcher))
        self.cmdline.assert_called_once_with(Path(f'/proc/{self.PID}/cmdline'))
        for args in ((self.script,), (b'--follow',),
                     (self.script + b'.old', b'--follow'),
                     (self.script, b'--follow-extra'),
                     (self.script + b' --follow',)):
            with self.subTest(args=args):
                self.cmdline.return_value = b'\0'.join((b'python3', *args, b''))
                self.assertIsNone(process_control.owned_pid(self.state, self.watcher))

    def test_owned_pid_ignores_missing_or_invalid_process_record(self):
        self.process_record.unlink()
        self.assertIsNone(process_control.owned_pid(self.state, self.watcher))
        self.process_record.write_text('{', encoding='utf-8')
        self.assertIsNone(process_control.owned_pid(self.state, self.watcher))
        self.cmdline.assert_not_called()

    def test_owned_pid_ignores_unreadable_cmdline(self):
        self.cmdline.side_effect = PermissionError('fixture cmdline is unreadable')
        self.assertIsNone(process_control.owned_pid(self.state, self.watcher))
        self.cmdline.assert_called_once_with(Path(f'/proc/{self.PID}/cmdline'))

    def test_stop_marks_stopped_and_signals_only_the_owned_pid(self):
        marker = self.state / 'STOPPED'
        self.cmdline.return_value = self.owned_cmdline.replace(b'--follow', b'--once')
        self.run_mode('stop')
        self.assertTrue(marker.is_file())
        self.kill.assert_not_called()

        marker.unlink()
        self.cmdline.return_value = self.owned_cmdline
        self.run_mode('stop')
        self.assertTrue(marker.is_file())
        self.kill.assert_called_once_with(self.PID, process_control.signal.SIGTERM)
        self.launch.assert_not_called()

    def test_keepalive_honors_stop_marker(self):
        (self.state / 'STOPPED').touch()
        self.run_mode('keepalive')
        self.cmdline.assert_not_called()
        self.assertEqual([], self.effects.mock_calls)
        self.assertFalse(self.keepalive.exists())

    def test_keepalive_leaves_fresh_owned_follower_running(self):
        self.seed_keepalive(age=30, fingerprint=self.fingerprint)
        self.run_mode('keepalive')
        self.cmdline.assert_called_once_with(Path(f'/proc/{self.PID}/cmdline'))
        self.assertEqual([], self.effects.mock_calls)
        self.assert_keepalive_record()

    def test_keepalive_launches_replacement_only_after_ownership_clears(self):
        for reason, age, fingerprint in (
            ('stale heartbeat', 181, self.fingerprint),
            ('changed fingerprint', 30, hashlib.sha256(b'old synthetic proxy').hexdigest()),
        ):
            with self.subTest(reason=reason):
                self.seed_keepalive(age, fingerprint)
                self.effects.reset_mock()
                self.cmdline.reset_mock()
                attempts = iter((self.owned_cmdline, self.owned_cmdline, b'other-process\0'))
                def read_cmdline(path):
                    self.effects.read_cmdline(path)
                    return next(attempts)

                self.cmdline.side_effect = read_cmdline
                self.run_mode('keepalive')

                proc_path = Path(f'/proc/{self.PID}/cmdline')
                args, kwargs = self.launch.call_args
                self.assertEqual(([str(self.watcher / 'run-watcher.sh')],), args)
                self.assertIs(kwargs['start_new_session'], True)
                self.assertEqual(subprocess.DEVNULL, kwargs['stdin'])
                self.assertIs(kwargs['stdout'], kwargs['stderr'])
                self.assertEqual(self.state / 'follower.out', Path(kwargs['stdout'].name))
                self.assertEqual([
                    call.read_cmdline(proc_path),
                    call.kill(self.PID, process_control.signal.SIGTERM),
                    call.read_cmdline(proc_path),
                    call.sleep(0.1),
                    call.read_cmdline(proc_path),
                    call.launch(*args, **kwargs),
                ], self.effects.mock_calls)
                self.assert_keepalive_record()

    def test_keepalive_raises_when_old_follower_never_releases_ownership(self):
        self.seed_keepalive(age=181, fingerprint=self.fingerprint)
        previous = self.keepalive.read_text(encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, '^old watcher did not stop; no second process launched$'):
            self.run_mode('keepalive')
        self.assertEqual([call(Path(f'/proc/{self.PID}/cmdline'))] * 31,
                         self.cmdline.call_args_list)
        self.assertEqual([call.kill(self.PID, process_control.signal.SIGTERM)] + [call.sleep(0.1)] * 30,
                         self.effects.mock_calls)
        self.launch.assert_not_called()
        self.assertEqual(previous, self.keepalive.read_text(encoding='utf-8'))


class DispatchTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.state = Path(folder)
        self.outbox = self.state / 'outbox'
        self.outbox.mkdir()
        self.receipts = self.state / 'receipts'
        self.config = self.state / 'runtime-config.json'
        write_json(self.state / 'state.json', {'pending': {}})

    def write_batch(self, filename, batch_id, event_key):
        batch = {
            'id': batch_id,
            'events': {event_key: {'kind': 'build-finish', 'path': f'jobs/{event_key}'}},
            'instructions': f'Inspect fixture batch {batch_id}',
        }
        write_json(self.outbox / filename, batch)
        return batch

    def test_missing_gate_keys_default_to_refusal(self):
        self.write_batch('queued.json', 'queued', 'build')
        for config in ({}, {'hooks_transferred': True}, {'shadow': False},
                       {'shadow': False, 'hooks_transferred': False}):
            with self.subTest(config=config):
                write_json(self.config, config)
                self.assertIsNone(dispatch.prepare(self.state))
                self.assertFalse(self.receipts.exists())

    def test_backlog_claims_in_filename_order_and_acknowledges_selected_ids(self):
        write_json(self.config, {'shadow': False, 'hooks_transferred': True})
        last = self.write_batch('30.json', 'alpha-id', 'last')
        first = self.write_batch('20.json', 'zeta-id', 'first')
        skipped = self.write_batch('10.json', 'skipped-id', 'skipped')
        self.receipts.mkdir()
        existing_receipt = self.receipts / f'{skipped["id"]}.json'
        write_json(existing_receipt, {'status': 'claimed', 'batch_ids': [skipped['id']]})
        prior_receipt = existing_receipt.read_text(encoding='utf-8')

        payload = dispatch.prepare(self.state)
        selected = [first['id'], last['id']]
        self.assertEqual({
            'batch_ids': selected,
            'state_file': str(self.state / 'state.json'),
            'events': {**first['events'], **last['events']},
            'instructions': first['instructions'],
        }, payload)
        self.assertEqual({f'{batch_id}.json' for batch_id in (selected[0], skipped['id'])},
                         {path.name for path in self.receipts.iterdir()})
        lead = self.receipts / f'{selected[0]}.json'
        self.assertEqual({'status': 'claimed', 'batch_ids': selected, 'burst_claim': True},
                         read_json(lead))
        self.assertIsNone(dispatch.prepare(self.state))
        dispatch.acknowledge(self.state, payload['batch_ids'])
        self.assertEqual({'status': 'delivered', 'batch_ids': selected, 'burst_claim': True},
                         read_json(lead))
        self.assertEqual({'status': 'delivered'}, read_json(self.receipts / f'{selected[1]}.json'))
        self.assertEqual(prior_receipt, existing_receipt.read_text(encoding='utf-8'))
        self.assertEqual({'10.json', '20.json', '30.json'}, {path.name for path in self.outbox.iterdir()})
        self.assertIsNone(dispatch.prepare(self.state))


class VerifyInputsTests(unittest.TestCase):
    EMBEDDED_PINS = {
        'build-brief.md': '4b57e42e8d0ee81aecc25b53b7c597ba2b913244094f85fa2170f66121007e0d',
        'grade-brief.md': '4d8dddffaac7bb5bfda06447714e4381ff67f233602e92099d7f67f65b135922',
        'AUDIT-BRIEF.md': 'cb2350de3fe8b18b04d38ceea6e5db294594649b17c85e7db93e907c3f0486df',
        'EVIDENCE-FLEET-RULES.md': '191883d3b72fcf48fb1253e30998085d6bfe4e80be51679e9ed02f83bdb8b9a5',
        'EVIDENCE-LANE-QUEUE.md': '3a7714df56b898ddbfc8c4fd396e889b308c5a1ce7df608f253e4772dca8aafb',
    }
    DEPENDENCY = 'fixtures/dependency.txt'
    PINNED_BYTES = b'pinned test dependency\n'

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(folder)
        source = Path(__file__).resolve().parents[1] / 'verify_inputs.py'
        self.script = root / source.name
        self.script.write_bytes(source.read_bytes())
        self.dependency = root / self.DEPENDENCY
        self.dependency.parent.mkdir()
        self.expected = hashlib.sha256(self.PINNED_BYTES).hexdigest()
        write_json(root / 'registration-spec.json', {'work_orders': {'build': {'dependencies': [
            {'path': self.DEPENDENCY, 'sha256': self.expected},
        ]}}})
        self.fixture_hashes = {}
        for filename, digest in self.EMBEDDED_PINS.items():
            data = f'synthetic pin fixture for {filename}\n'.encode()
            (root / filename).write_bytes(data)
            self.fixture_hashes[data] = digest

    def run_verifier(self, dependency_bytes):
        self.dependency.write_bytes(dependency_bytes)
        real_sha256 = hashlib.sha256

        def fixture_sha256(data):
            if data in self.fixture_hashes:
                return Mock(hexdigest=Mock(return_value=self.fixture_hashes[data]))
            return real_sha256(data)

        output = io.StringIO()
        with patch.object(hashlib, 'sha256', side_effect=fixture_sha256) as hash_file:
            with redirect_stdout(output), self.assertRaises(SystemExit) as exit_result:
                runpy.run_path(str(self.script), run_name='__main__')
        hash_file.assert_has_calls([call(data) for data in (*self.fixture_hashes, dependency_bytes)],
                                   any_order=True)
        report = json.loads(output.getvalue())
        actual = real_sha256(dependency_bytes).hexdigest()
        passed = actual == self.expected
        self.assertEqual(0 if passed else 1, exit_result.exception.code)
        self.assertEqual(6, report['run'])
        self.assertEqual(6 if passed else 5, report['passed'])
        self.assertCountEqual([
            {'path': self.DEPENDENCY, 'expected': self.expected, 'actual': actual, 'passed': passed},
            *({'path': name, 'expected': digest, 'actual': digest, 'passed': True}
              for name, digest in self.EMBEDDED_PINS.items()),
        ], report['checks'])

    def test_verifier_exits_zero_with_matching_dependency(self):
        self.run_verifier(self.PINNED_BYTES)

    def test_verifier_exits_one_with_mismatching_dependency(self):
        self.run_verifier(b'changed test dependency\n')
