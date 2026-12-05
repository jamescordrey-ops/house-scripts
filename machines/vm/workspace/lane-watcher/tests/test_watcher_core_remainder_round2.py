import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import lane_watcher as lw
import safety_net


class DrainHeartbeatTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.now = 1000
        self.source = {
            'id': 'builder', 'kind': 'jobs', 'host': 'handheld-ts',
            'path': str(directory / 'jobs'), 'grade_builder_seat': 1,
        }
        config = {
            'sources': [self.source], 'shadow': False, 'cutover': True,
            'hooks_transferred': True,
            'grade_dispatch': {
                'enabled': True, 'home': str(directory),
                'staging_root': str(directory / 'grades'),
            },
        }
        with patch('grade_dispatcher.shutil.which', return_value=None):
            self.watcher = lw.Watcher(directory / 'state', config, reader=lambda _: [],
                                      clock=lambda: self.now)
        self.enterContext(patch.object(lw, 'CM_DIR', directory / 'cm'))
        self.enterContext(patch.object(lw, 'production_action'))
        self.calls = []

    def submitted(self, name, **attempt_fields):
        dispatcher = self.watcher.grade_dispatch
        event = {'kind': 'build-finish', 'source': self.source['id'],
                 'path': str(Path(self.source['path']) / name / 'status.txt'), 'version': 1}
        dispatcher.collect(name, event)
        row = next(row for row in dispatcher.jobs.values() if row['event'] == event)
        row.update(phase='submitted', spec={'package': name})
        row['attempts'].append(dict(unit=name, host=self.source['host'], seat=2,
                                    status='submitted', deadline=self.now + 600,
                                    **attempt_fields))
        self.watcher.save()
        return row

    def expect_probe(self, argv, program, timeout, unit):
        self.assertEqual(['ssh', self.source['host'], 'python3 -'],
                         [argv[0], *argv[-2:]])
        self.assertEqual(45, timeout)
        request = program.rpartition('\nprint(')[2]
        self.assertIn("respond('probe',", request)
        self.assertIn(json.dumps(unit), request)
        self.calls.append(unit)

    def test_drain_of_five_timed_out_grades_keeps_heartbeat_fresh(self):
        names = [f'grade-{index}' for index in range(5)]
        rows = [self.submitted(name) for name in names]
        heartbeat = self.watcher.directory / 'heartbeat.json'
        ages = []
        timeout_ages = []
        issues = []

        def heartbeat_age():
            return self.now - json.loads(heartbeat.read_text())['time']

        def timeout_probe(argv, *, input, timeout, **kwargs):
            self.expect_probe(argv, input, timeout, names[len(self.calls)])
            for _ in range(timeout // 15):
                self.now += 15
                ages.append(heartbeat_age())
                if heartbeat_age():
                    # Give the poll's real heartbeat timer a chance to write
                    # while SSH is still blocked, using an accelerated timer.
                    deadline = time.monotonic() + 0.15
                    while heartbeat_age() and time.monotonic() < deadline:
                        time.sleep(0.001)
            timeout_ages.append(heartbeat_age())
            issues.extend(safety_net.inspect(self.watcher.directory, now=self.now))
            raise subprocess.TimeoutExpired(argv, timeout)

        with (patch.object(lw, 'DRAIN_HEARTBEAT_SECONDS', 0.01, create=True),
              patch.object(lw.subprocess, 'run', side_effect=timeout_probe)):
            self.watcher.poll()

        self.assertEqual(names, self.calls)
        self.assertEqual(['submitted'] * 5, [row['phase'] for row in rows])
        self.assertEqual(225, self.now - 1000)
        self.assertLess(max(ages), 180, f'age at each SSH timeout: {timeout_ages}')
        self.assertLess(max(ages), 45, f'age at each SSH timeout: {timeout_ages}')
        self.assertEqual([], issues)

    def test_drain_outcomes_unchanged_with_heartbeat(self):
        ready = self.submitted('ready', sample=['job-ready', 100])
        failed = self.submitted('failed')
        failed['attempts'].insert(0, {'unit': 'previous', 'status': 'dead'})
        self.watcher.save()
        board = self.watcher.grade_dispatch.board = Mock()
        responses = iter([
            ('ready', {'status': 'active', 'job': 'job-ready', 'size': 140}),
            ('failed', {'status': 'dead', 'job': 'job-failed'}),
        ])

        def probe(argv, *, input, timeout, **kwargs):
            unit, status = next(responses)
            self.expect_probe(argv, input, timeout, unit)
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(status))

        with patch.object(lw.subprocess, 'run', side_effect=probe):
            self.watcher.poll()

        self.assertEqual(['ready', 'failed'], self.calls)
        self.assertEqual('launched', ready['phase'])
        self.assertEqual(('launched', 'job-ready'),
                         (ready['attempts'][-1]['status'], ready['attempts'][-1]['job']))
        self.assertTrue(ready['board_recorded'])
        board.assert_called_once_with(self.watcher.grade_dispatch.config, 'ready', ready['attempts'][-1])
        self.assertEqual('held', failed['phase'])
        self.assertEqual(('dead', 'job-failed'),
                         (failed['attempts'][-1]['status'], failed['attempts'][-1]['job']))
        self.assertEqual('grade-retry-exhausted', failed['reason'])
        persisted = json.loads((self.watcher.directory / 'state.json').read_text())
        self.assertEqual(self.watcher.grade_dispatch.jobs, persisted['grade_dispatch'])
        wakes = [event for batch in (self.watcher.directory / 'outbox').glob('*.json')
                 for event in json.loads(batch.read_text())['events'].values()]
        self.assertEqual([{
            **failed['event'], 'kind': 'grade-dispatch-hold', 'reason': 'grade-retry-exhausted',
        }], wakes)
