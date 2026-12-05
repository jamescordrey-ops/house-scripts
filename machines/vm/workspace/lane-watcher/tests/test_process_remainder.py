"""Regressions for watcher control, dispatch and health reporting."""
from contextlib import redirect_stderr
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ack_reconcile
import dispatch
import process_control
import safety_net


TREE = Path(__file__).resolve().parents[1]


def write_json(path, data):
    path.write_text(json.dumps(data), encoding='utf-8')


class FixtureTest(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))


class ProcessTests(FixtureTest):
    PID = 12345
    NOW = 10_000

    def setUp(self):
        super().setUp()
        self.record = self.state / 'process.json'
        self.keepalive = self.state / 'keepalive.json'
        self.heartbeat = self.state / 'heartbeat.json'
        write_json(self.record, {'pid': self.PID})
        self.enterContext(patch.dict(os.environ, {
            'LANE_WATCH_STATE': str(self.state),
            'LANE_WATCH_DIR': str(TREE),
            'TUNNEL_PROXY': '',
            'HTTPS_PROXY': '',
        }))
        self.cmdline = self.enterContext(patch.object(Path, 'read_bytes', return_value=self.argv(self.state)))
        self.stat_path = Path(f'/proc/{self.PID}/stat')
        real_read_text = Path.read_text

        def read_text(path, *args, **kwargs):
            if path == self.stat_path:
                return f"{self.PID} (watcher ) process) S" + " 0"*18 + f" {self.start} 0"
            return real_read_text(path, *args, **kwargs)

        self.start = 103
        self.enterContext(patch.object(Path, 'read_text', autospec=True, side_effect=read_text))
        self.kill = self.enterContext(patch.object(os, 'kill'))
        self.launch = self.enterContext(patch.object(process_control.subprocess, 'Popen'))
        self.enterContext(patch.object(process_control.time, 'time', return_value=self.NOW))

    def argv(self, state):
        return b'\0'.join((b'python3', os.fsencode(TREE / 'lane_watcher.py'),
                           b'--state-dir', os.fsencode(state), b'--follow', b''))

    def run_mode(self, mode='keepalive'):
        with patch.object(sys, 'argv', ['process_control.py', mode]):
            process_control.main()

    def test_pid_for_other_state_directory_is_never_signalled(self):
        self.assertEqual(self.PID, process_control.owned_pid(self.state, TREE))
        self.cmdline.return_value = self.argv(self.state / 'other')
        self.assertIsNone(process_control.owned_pid(self.state, TREE))
        self.run_mode('stop')
        (self.state / 'STOPPED').unlink()
        self.run_mode()
        self.kill.assert_not_called()
        self.launch.assert_called_once()

    def test_recorded_start_time_rejects_pid_reuse_across_keepalive_runs(self):
        fresh = hashlib.sha256(b'').hexdigest()
        write_json(self.keepalive, {'fingerprint': fresh})
        write_json(self.heartbeat, {'time': self.NOW})
        self.run_mode()  # Record the identity of the live follower seen by keepalive.
        saved = json.loads(self.keepalive.read_text())
        self.assertEqual((self.PID, self.start), (saved.get('pid'), saved.get('start_time')))
        self.start += 1
        self.assertIsNone(process_control.owned_pid(self.state, TREE))
        self.run_mode()
        self.assertIsNone(process_control.owned_pid(self.state, TREE))
        self.run_mode('stop')
        self.kill.assert_not_called()
        self.launch.assert_called_once()

    def test_damaged_keepalive_recovers_with_dead_follower(self):
        self.keepalive.write_text('{')
        self.cmdline.side_effect = FileNotFoundError
        with redirect_stderr(io.StringIO()) as output:
            self.run_mode()
        self.assertIn('keepalive.json', output.getvalue())
        self.assertEqual(self.NOW, json.loads(self.keepalive.read_text())['time'])
        self.kill.assert_not_called()
        self.launch.assert_called_once()

    def assert_invalid_pid_recovers(self, value):
        write_json(self.record, {'pid': value})
        self.assertIsNone(process_control.owned_pid(self.state, TREE))
        self.run_mode('stop')
        self.assertTrue((self.state / 'STOPPED').exists())
        (self.state / 'STOPPED').unlink()
        self.run_mode()
        self.cmdline.assert_not_called()
        self.kill.assert_not_called()
        self.launch.assert_called_once()

    def test_null_pid_recovers_without_signal(self):
        self.assert_invalid_pid_recovers(None)

    def test_string_pid_recovers_without_signal(self):
        self.assert_invalid_pid_recovers(str(self.PID))

    def test_string_heartbeat_is_stale_but_does_not_authorize_signal(self):
        write_json(self.heartbeat, {'time': str(self.NOW)})
        self.cmdline.return_value = self.argv(self.state / 'unowned')
        self.run_mode()
        self.kill.assert_not_called()
        self.launch.assert_called_once()

        # A malformed heartbeat is stale for a separately verified owner.
        self.cmdline.return_value = self.argv(self.state)
        self.kill.side_effect = lambda *_: self.record.unlink()
        self.run_mode()
        self.kill.assert_called_once_with(self.PID, process_control.signal.SIGTERM)
        self.assertEqual(2, self.launch.call_count)

    def test_empty_tunnel_override_uses_rotated_effective_proxy(self):
        self.record.unlink()
        for host in ('first', 'second'):
            host_proxy = f'http://{host}.invalid:8080'
            with patch.dict(os.environ, {'HTTPS_PROXY': host_proxy}):
                self.run_mode()
            effective = f'http://{host}.invalid:3130'
            self.assertEqual(hashlib.sha256(effective.encode()).hexdigest(),
                             json.loads(self.keepalive.read_text())['fingerprint'])
        self.kill.assert_not_called()
        self.assertEqual(2, self.launch.call_count)


class DispatchTests(FixtureTest):
    def setUp(self):
        super().setUp()
        self.outbox = self.state / 'outbox'
        self.outbox.mkdir()
        self.receipts = self.state / 'receipts'
        self.receipts.mkdir()
        self.config = self.state / 'runtime-config.json'
        write_json(self.config, {'shadow': False, 'hooks_transferred': True})
        write_json(self.state / 'state.json', {})

    def batch(self, batch_id):
        write_json(self.outbox / f'{batch_id}.json',
                   {'id': batch_id, 'events': {batch_id: {'kind': 'build-finish'}},
                    'instructions': f'Check {batch_id}'})

    def test_damaged_outbox_is_isolated_and_receipted_entry_is_not_opened(self):
        (self.outbox / 'broken.json').write_text('{')
        write_json(self.outbox / 'wrong-shape.json', [])
        self.batch('delivered')
        write_json(self.receipts / 'delivered.json', {'status': 'delivered'})
        write_json(self.receipts / 'legacy.json', {'status': 'claimed', 'batch_ids': ['legacy', 'valid']})
        self.batch('valid')
        real_read_text = Path.read_text

        def read_text(path, *args, **kwargs):
            if path == self.outbox / 'delivered.json':
                raise AssertionError('receipted outbox entry was opened')
            return real_read_text(path, *args, **kwargs)

        with redirect_stderr(io.StringIO()) as diagnostics, patch.object(
                Path, 'read_text', autospec=True, side_effect=read_text):
            payload = dispatch.prepare(self.state)
        self.assertEqual(['valid'], payload['batch_ids'])
        self.assertEqual({'valid'}, payload['events'].keys())
        for name in ('broken.json', 'wrong-shape.json'):
            self.assertIn(name, diagnostics.getvalue())
        self.assertNotIn('delivered.json', diagnostics.getvalue())
        self.assertEqual({'status': 'claimed', 'batch_ids': ['valid']},
                         json.loads((self.receipts / 'valid.json').read_text()))

    def test_failed_claim_leaves_zero_new_claims_and_retry_needs_one_commit(self):
        self.batch('first')
        self.batch('second')
        replace = os.replace

        def with_rename_budget(limit):
            def commit(source, destination):
                nonlocal limit
                if not limit:
                    raise OSError(errno.ENOSPC, 'fixture volume exhausted during claim')
                limit -= 1
                return replace(source, destination)
            return commit

        with patch.object(os, 'replace', side_effect=with_rename_budget(0)):
            with self.assertRaisesRegex(OSError, 'fixture volume exhausted'):
                dispatch.prepare(self.state)
        self.assertEqual([], list(self.receipts.glob('*.json')))

        with patch.object(os, 'replace', side_effect=with_rename_budget(1)) as rename:
            payload = dispatch.prepare(self.state)
        rename.assert_called_once()
        self.assertEqual(['first', 'second'], payload['batch_ids'])
        self.assertIsNone(dispatch.prepare(self.state))
        issues = safety_net.inspect(self.state)
        self.assertIn('wake delivery uncertain; reconcile batch first', issues)
        self.assertIn('wake delivery uncertain; reconcile batch second', issues)
        claims = ack_reconcile.receipt_paths(self.state)
        report = ack_reconcile.reconcile(claims, {'first'}, dry_run=False)
        self.assertEqual(['first'], report['left_claimed'])
        report = ack_reconcile.reconcile(claims, {'first', 'second'}, dry_run=False)
        self.assertEqual(['first'], report['acked'])
        self.assertIsNone(dispatch.prepare(self.state))
        self.assertFalse(any('wake delivery uncertain' in issue for issue in safety_net.inspect(self.state)))

    def test_transfer_gate_refuses_strings_numbers_and_missing(self):
        self.batch('valid')
        for config in ({'shadow': False, 'hooks_transferred': 'false'},
                       {'shadow': 0, 'hooks_transferred': True},
                       {'shadow': False, 'hooks_transferred': 1},
                       {'hooks_transferred': True}, {'shadow': False}, None):
            write_json(self.config, config)
            self.assertIsNone(dispatch.prepare(self.state), config)
            self.assertEqual([], list(self.receipts.iterdir()))


class VerifierTests(FixtureTest):
    EMBEDDED = ('build-brief.md', 'grade-brief.md', 'AUDIT-BRIEF.md',
                'EVIDENCE-FLEET-RULES.md', 'EVIDENCE-LANE-QUEUE.md')

    def setUp(self):
        super().setUp()
        self.script = self.state / 'verify_inputs.py'
        shutil.copyfile(TREE / self.script.name, self.script)
        self.digest = hashlib.sha256(b'fixture').hexdigest()
        for name in (*self.EMBEDDED, 'present.txt'):
            (self.state / name).write_bytes(b'fixture')

    def verify(self, pins):
        write_json(self.state / 'registration-spec.json',
                   {'work_orders': {'build': {'dependencies': [
                       {'path': name, 'sha256': digest} for name, digest in pins
                   ]}}})
        return subprocess.run([sys.executable, self.script], capture_output=True, text=True, timeout=10)

    def test_conflicting_pins_name_duplicate_paths_including_embedded_overlap(self):
        result = self.verify([('present.txt', '0'*64), ('present.txt', self.digest),
                              ('build-brief.md', self.digest)])
        self.assertEqual(1, result.returncode, result.stderr)
        rows = {row['path']: row for row in json.loads(result.stdout)['checks']}
        for name in ('present.txt', 'build-brief.md'):
            self.assertFalse(rows[name]['passed'], name)
            self.assertIn('conflicting pins', rows[name].get('error', ''), name)
            self.assertIn(self.digest, rows[name]['expected'], name)

    def test_missing_and_unreadable_pins_leave_a_complete_report(self):
        (self.state / 'unreadable').mkdir()
        result = self.verify([('missing.txt', self.digest), ('unreadable', self.digest),
                              ('present.txt', self.digest), ('present.txt', self.digest)])
        self.assertEqual(1, result.returncode)
        report = json.loads(result.stdout)
        self.assertEqual(8, report['run'])
        self.assertEqual(1, report['passed'])
        rows = {row['path']: row for row in report['checks']}
        for name in ('missing.txt', 'unreadable'):
            self.assertFalse(rows[name]['passed'])
            self.assertIsNone(rows[name]['actual'])
        self.assertTrue(rows['present.txt']['passed'])
        self.assertEqual(set(self.EMBEDDED) | {'missing.txt', 'unreadable', 'present.txt'}, rows.keys())


class SafetyNetTests(FixtureTest):
    NOW = 10_000

    def setUp(self):
        super().setUp()
        write_json(self.state / 'heartbeat.json', {'time': self.NOW})
        self.events = self.state / 'events.jsonl'
        self.events.touch()

    def test_bad_receipts_do_not_hide_claims_heartbeat_or_grade_dispatch(self):
        receipts = self.state / 'receipts'
        receipts.mkdir()
        (receipts / 'broken.json').write_text('{')
        write_json(receipts / 'array.json', [])
        (receipts / 'unreadable.json').mkdir()
        write_json(receipts / 'claimed.json', {'status': 'claimed'})
        write_json(self.state / 'heartbeat.json', {'time': 0})
        write_json(self.state / 'state.json', {'grade_dispatch': {
            'job': {'phase': 'uncertain', 'attempts': [{'unit': 'fixture-unit'}]},
        }})
        issues = safety_net.inspect(self.state, now=self.NOW)
        for name in ('broken.json', 'array.json', 'unreadable.json'):
            self.assertTrue(any(name in issue for issue in issues), issues)
        self.assertIn('wake delivery uncertain; reconcile batch claimed', issues)
        self.assertIn('watcher heartbeat stale over 180s', issues)
        self.assertIn('grade launch uncertain; reconcile unit fixture-unit', issues)

    def test_saved_failure_streak_survives_aging_out_of_log(self):
        self.events.write_text(json.dumps({'time': self.NOW - 3601, 'source': 'relay',
                                           'action': 'source-unreadable'}) + '\n')
        write_json(self.state / 'fail-streaks.json', {'relay': 3, 'healthy': 0})
        issues = safety_net.inspect(self.state, now=self.NOW)
        self.assertEqual(1, len(issues))
        self.assertIn('relay', issues[0])


class DoorbellTests(FixtureTest):
    def setUp(self):
        super().setUp()
        state_path = self.state / 'hooks/state'
        state_path.mkdir(parents=True)
        self.doorbell = state_path / 'doorbell.state'
        self.doorbell.write_text('hb_hh=9099\nhbal_hh=9000\nhb_tc=9100\nhbal_tc=\n')
        bins = self.state / 'bin'
        bins.mkdir()
        date = bins / 'date'
        date.write_text('#!/bin/bash\nprintf "10000\\n"\n')
        date.chmod(0o700)
        ssh = bins / 'ssh'
        ssh.write_text("""#!/bin/bash
case "$*" in
  *handheld-ts*HEARTBEAT*)
    if [[ -z "${HEARTBEAT:-}" ]]; then exit 255; fi
    printf '%s.123 doorbell HEARTBEAT fixture\\n' "$HEARTBEAT" ;;
  *pclinux-ts*HEARTBEAT*) printf '9995 doorbell HEARTBEAT fixture\\n' ;;
  *thinkcentre-ts*RING*) printf '9999 doorbell RING fixture\\n' ;;
esac
""")
        ssh.chmod(0o700)
        runtime = self.state / 'runtime.sh'
        runtime.write_text("""log() { :; }
silent() { :; }
wake() { printf '%s\\n' "$2" >> "$HOME/wakes"; return "$WAKE_STATUS"; }
""")
        self.env = {
            **os.environ, 'HOME': str(self.state), 'PATH': str(bins) + ':' + os.environ['PATH'],
            'HATCH_HOOK_RUNTIME': str(runtime), 'HTTPS_PROXY': 'http://proxy.invalid:8080',
            'HATCH_HOOK_DRY_RUN': '0',
        }

    def run_doorbell(self, *, status=0, heartbeat=''):
        return subprocess.run(
            ['bash', TREE / 'doorbell-heartbeat-only.sh'],
            env={**self.env, 'WAKE_STATUS': str(status), 'HEARTBEAT': heartbeat},
            capture_output=True, text=True, timeout=10,
        )

    def stored_state(self):
        return dict(line.split('=', 1) for line in self.doorbell.read_text().splitlines())

    def wakes(self):
        path = self.state / 'wakes'
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_cached_epoch_alerts_when_current_read_fails(self):
        result = self.run_doorbell()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual([{'stale_age_s': {'hh': 901}, 'heartbeat_read_failed': ['hh']}],
                         self.wakes())
        stored = self.stored_state()
        self.assertEqual('9099', stored['hbal_hh'])
        self.assertEqual('', stored['hbal_tc'])  # Exactly 900 seconds.
        self.assertEqual(hashlib.md5(b'9999 doorbell RING fixture').hexdigest(), stored['tc'])
        self.assertEqual(0, self.run_doorbell().returncode)
        self.assertEqual(1, len(self.wakes()))

    def test_failed_wake_leaves_epoch_pending_and_retries_from_cache(self):
        result = self.run_doorbell(status=7, heartbeat='9050')
        self.assertEqual(7, result.returncode, result.stderr)
        self.assertEqual('9000', self.stored_state()['hbal_hh'])
        self.assertEqual('9050', self.stored_state()['hb_hh'])
        result = self.run_doorbell()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual('9050', self.stored_state()['hbal_hh'])
        self.assertEqual([{'stale_age_s': {'hh': 950}},
                          {'stale_age_s': {'hh': 950}, 'heartbeat_read_failed': ['hh']}],
                         self.wakes())
