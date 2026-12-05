"""SSH reuse and source recovery tests for lane-watcher-source-fix-1."""
import datetime as dt
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import lane_watcher as lw
import safety_net

NOW = dt.datetime(2026, 11, 16, 22, tzinfo=ZoneInfo('America/New_York')).timestamp()


class SshMultiplexTests(unittest.TestCase):
    def test_read_ssh_argv_reuses_one_connection_per_host(self):
        captured = {}

        def fake_command(argv, *, input=None):
            captured['argv'] = argv
            return ''

        with patch.object(lw, 'command', fake_command):
            lw.ssh({'host': 'handheld-ts'}, 'program')
        argv = captured['argv']
        self.assertIn('ControlMaster=auto', argv)
        self.assertTrue(any(a.startswith('ControlPath=') for a in argv))
        self.assertIn('ControlPersist=180', argv)
        self.assertEqual(argv[-2], 'handheld-ts')

    def test_mechanical_action_ssh_argv_reuses_connection(self):
        captured = {}

        def fake_command(argv, *, input=None):
            captured['argv'] = argv
            return ''

        with patch.object(lw, 'command', fake_command):
            lw.production_action('heartbeat', {'time': NOW})
        self.assertIn('ControlMaster=auto', captured['argv'])

    def test_relay_uses_shared_ssh_argv_and_parses_all_pages(self):
        pages = (' [{"id": 1, "performed_via_github_app": {"slug": "connector"}}]'
                 '\n[{"id": 2, "performed_via_github_app": null}, {"id": 3}] ')
        remote = 'gh api --paginate "repos/jamescordrey-ops/six-muse-relay/issues/1/comments?per_page=100"'
        with patch.object(lw, 'command', return_value=pages) as command:
            rows = lw.relay({'id': 'six', 'kind': 'relay'})
        command.assert_called_once()
        argv, = command.call_args.args
        self.assertIn('ControlMaster=auto', argv)
        self.assertIn('ControlPath=' + str(lw.CM_DIR / 'cm-%C'), argv)
        self.assertIn('ControlPersist=180', argv)
        self.assertEqual(argv[-2:], ['pclinux-ts', remote])
        self.assertNotIn('pclinux-ts-ssh.sh', Path(lw.__file__).read_text())
        self.assertEqual(rows, [{'id': 1, 'slug': 'connector'},
                                {'id': 2, 'slug': ''}, {'id': 3, 'slug': ''}])

    def test_poll_pool_is_capped(self):
        self.assertLessEqual(lw.POLL_WORKERS, 6)


class HangingSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / 'state'
        self.now = NOW

    def watcher(self, reader):
        spec = dict(id='conveyor', kind='conveyor', path='/nonexistent')
        return lw.Watcher(self.state, dict(sources=[spec], shadow=True),
                          reader=reader, clock=lambda: self.now)

    def safety_issues(self):
        (self.state / 'heartbeat.json').write_text(json.dumps({'time': self.now}))
        return safety_net.inspect(self.state, now=self.now)

    def test_slow_source_twice_then_recovers_stays_healthy(self):
        calls = {'n': 0}

        def hanging_then_ok(spec):
            calls['n'] += 1
            if calls['n'] <= 2:
                raise subprocess.TimeoutExpired(cmd='ssh', timeout=45)
            return []

        w = self.watcher(hanging_then_ok)
        w.poll()
        w.poll()
        issues = self.safety_issues()
        self.assertFalse(any('conveyor' in i for i in issues), issues)
        w.poll()  # the source recovers
        self.assertEqual(w.fail_streaks['conveyor'], 0)
        issues = self.safety_issues()
        self.assertFalse(any('conveyor' in i for i in issues), issues)

    def test_three_consecutive_failures_marks_source_degraded(self):
        def always_hanging(spec):
            raise subprocess.TimeoutExpired(cmd='ssh', timeout=45)

        w = self.watcher(always_hanging)
        for _ in range(3):
            w.poll()
        self.assertEqual(w.fail_streaks['conveyor'], 3)
        issues = self.safety_issues()
        self.assertTrue(any('conveyor' in i for i in issues), issues)

    def test_single_oserror_does_not_mark_degraded(self):
        def one_drop(spec):
            raise OSError('command failed rc=1')

        w = self.watcher(one_drop)
        w.poll()
        issues = self.safety_issues()
        self.assertFalse(any('conveyor' in i for i in issues), issues)


class PollRecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.now = NOW
        self.failing = True

    def watcher(self, reader, **config):
        watcher = lw.Watcher(self.state, {'sources': [], **config}, reader=reader,
                             clock=lambda: self.now)
        watcher.save()
        return watcher

    def streak(self, source):
        return json.loads((self.state / 'fail-streaks.json').read_text())[source]

    def check_recovery(self, watcher, source, success_rows):
        state_file = self.state / 'state.json'
        events_file = self.state / 'events.jsonl'
        failure_rows = []
        for streak in range(1, 4):
            watcher.poll()
            self.assertEqual(self.streak(source), streak)
            failure_rows.append({'action': 'source-unreadable', 'time': self.now,
                                 'source': source, 'error': 'OSError', 'retry': True})
            self.now += 60

        self.now += 901
        self.assertIn('source had repeated read failures in last hour: ' + source,
                      safety_net.inspect(self.state, now=self.now))
        previous_state = state_file.read_bytes()
        self.failing = False
        watcher.poll()
        self.assertEqual(self.streak(source), 0)
        self.assertEqual(safety_net.inspect(self.state, now=self.now), [])

        rows = failure_rows + [{'time': self.now, **row} for row in success_rows]
        self.assertEqual(events_file.read_text(),
                         ''.join(json.dumps(row, sort_keys=True) + '\n' for row in rows))
        if source == 'mechanical-cycle':
            expected = json.loads(previous_state)
            expected['last_cycle'] = self.now
            self.assertEqual(json.loads(state_file.read_bytes()), expected)
        elif source == 'listener':
            expected = json.loads(previous_state)
            expected['schedule'][source] = self.now
            self.assertEqual(json.loads(state_file.read_bytes()), expected)
        else:
            self.assertEqual(state_file.read_bytes(), previous_state)

    def test_listener_success_clears_persisted_streak(self):
        def read_listener(spec):
            if self.failing:
                raise OSError('listener read failed')
            return {'processed': {'one': {}, 'two': {}}}

        watcher = self.watcher(read_listener, sources=[{'id': 'listener', 'kind': 'listener'}])
        self.check_recovery(watcher, 'listener', [{'action': 'listener-observed', 'count': 2}])

    def test_sweep_heartbeat_success_clears_persisted_streak(self):
        watcher = self.watcher(None, shadow=False, cutover=True)

        def write_heartbeat(kind, payload):
            self.assertEqual(kind, 'heartbeat')
            if self.failing:
                raise OSError('heartbeat write failed')

        with patch.object(lw, 'production_action', write_heartbeat):
            self.check_recovery(watcher, 'sweep-heartbeat', [])

    def check_mechanical_recovery(self, used_percent, decision, cycle_expected):
        reading = {'mtime': NOW, 'sample_time': NOW, 'used_percent': used_percent}
        allowance = {'date': '2026-11-16', 'day_start_used': 49,
                     'global_daily_cap': 12, 'points_sub_budget': 12}

        def read_budget(spec):
            if self.failing:
                raise OSError('budget read failed')
            return reading if spec['kind'] == 'pool' else allowance

        watcher = self.watcher(read_budget, mechanical=True, shadow=False,
                               restock_enabled=True, cutover=True,
                               pools=[{'kind': 'pool'}], allowance={'kind': 'allowance'})
        success_rows = [{'action': 'pool-reading', 'trigger': 'conveyor-cycle',
                         'decision': decision, **reading}]
        if cycle_expected:
            success_rows.append({'action': 'cycle-triggered'})
        with patch.object(lw, 'production_action') as action:
            self.check_recovery(watcher, 'mechanical-cycle', success_rows)
        expected_actions = ['heartbeat'] * 3
        if cycle_expected:
            expected_actions.append('cycle')
        self.assertEqual([call.args[0] for call in action.call_args_list],
                         expected_actions + ['heartbeat'])

    def test_mechanical_cycle_success_clears_persisted_streak(self):
        self.check_mechanical_recovery(50, 'allowed', cycle_expected=True)

    def test_mechanical_cycle_budget_denial_clears_persisted_streak(self):
        self.check_mechanical_recovery(62, 'daily-cap', cycle_expected=False)


if __name__ == '__main__':
    unittest.main()
