"""Trigger attribution (framework-trigger-1): a cycle fired by a doorbell
ring names the ring's identity in the cycle's own record.

The change is deliberately shape-preserving: a cycle with no trigger
writes the exact history line and returns the exact result dict it always
did (tests.test_history pins both). A cycle with a trigger adds one
'trigger' key to both. api_ctl.py's cycle op forwards an optional trigger
JSON (argv[2] or CONVEYOR_TRIGGER_JSON) as the conveyor_drive call body.
"""
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

import conveyor
from tests.test_conveyor import Scratch

TRIGGER = {'source': 'doorbell',
           'host': 'handheld',
           'finish_file': '/home/bazzite/claude-jobs/trigger-proof/status.txt',
           'ring_epoch_ms': 1794760000123}


class TriggerCycle(Scratch):
    def setUp(self):
        super().setUp()
        self.history = self.root / 'history.jsonl'
        self.record(state='accepted', machine='handheld', work_orders={
            'build': {'job': {'seat': 2, 'job_id': 'audit-job', 'launched_at': 1},
                      'state': 'finished-unverified'}})
        real_atomic = conveyor.atomic
        shadow = self.root / 'shadow'
        shadow.mkdir()

        def scratch_atomic(path, value):
            if path == Path('/shadow/conveyor-latest.json'):
                path = shadow / 'conveyor-latest.json'
            return real_atomic(path, value)

        for name, replacement in [('atomic', scratch_atomic),
                                  ('run_program', lambda *a, **kw: self.fail('network forbidden'))]:
            mocked = patch.object(conveyor, name, side_effect=replacement)
            mocked.start()
            self.addCleanup(mocked.stop)
        previous_umask = os.umask(0)
        self.addCleanup(os.umask, previous_umask)

    def run_cycle(self, trigger=None, marker=100000):
        with (patch.object(conveyor, 'CHIEF_ROLLOUT_PROFILE', None),
              patch.object(conveyor.time, 'time', return_value=marker)):
            return conveyor.cycle(trigger)

    def history_lines(self):
        return [json.loads(l) for l in self.history.read_text().splitlines()]

    def test_untriggered_cycle_keeps_exact_shape(self):
        result = self.run_cycle()
        self.assertEqual(result, {'packages': {'pkg': 'accepted'}, 'probed_at': 100000})
        (line,) = self.history_lines()
        self.assertEqual(set(line), {'ts', 'lanes'})
        self.assertEqual(line['ts'], 100000)

    def test_triggered_cycle_records_ring_identity(self):
        result = self.run_cycle(trigger=TRIGGER)
        self.assertEqual(result['trigger'], TRIGGER)
        self.assertEqual(result['packages'], {'pkg': 'accepted'})
        (line,) = self.history_lines()
        self.assertEqual(line['trigger'], TRIGGER)
        self.assertEqual(line['trigger']['host'], 'handheld')
        self.assertEqual(line['trigger']['ring_epoch_ms'], 1794760000123)

    def test_main_attributes_only_the_first_cycle(self):
        seen = []

        def fake_cycle(trigger=None):
            seen.append(trigger)
            return {'packages': {}}

        ticks = iter([0, 0, 100])
        with patch.object(conveyor, 'cycle', side_effect=fake_cycle), \
                patch.object(conveyor.time, 'monotonic', side_effect=lambda: next(ticks)), \
                patch.object(conveyor.time, 'sleep', side_effect=lambda s: None):
            conveyor.main(10, TRIGGER)
        self.assertEqual(seen, [TRIGGER, None])


def load_api_ctl():
    """Load the staged api_ctl.py with a stubbed deploy_windmill module."""
    stub = types.ModuleType('deploy_windmill')
    stub.WS = 'agent-browser-pipeline'
    stub.call = lambda *a, **kw: None
    sys.modules['deploy_windmill'] = stub
    path = Path(conveyor.__file__).with_name('api_ctl.py')
    spec = importlib.util.spec_from_file_location('api_ctl_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ApiCtlTrigger(unittest.TestCase):
    def run_cycle_op(self, argv, env_trigger=None):
        module = load_api_ctl()
        calls = []

        def fake_call(method, path, body=None, **kw):
            calls.append({'method': method, 'path': path, 'body': body})
            if path == '/auth/login':
                return 'token-value'
            return {'probed_at': 1}

        env = {} if env_trigger is None else {'CONVEYOR_TRIGGER_JSON': env_trigger}
        out = io.StringIO()
        # api_ctl's login reads the ThinkCentre admin-password path inline
        # while building the call body; stand in for Path so the read
        # succeeds off the ThinkCentre.
        fake_path = unittest.mock.MagicMock()
        fake_path.return_value.read_text.return_value.strip.return_value = 'pw'
        with patch.object(module, 'call', side_effect=fake_call), \
                patch.object(module, 'Path', fake_path), \
                patch.object(sys, 'argv', argv), \
                patch.dict(os.environ, env, clear=False), \
                patch('sys.stdout', out):
            if env_trigger is None:
                os.environ.pop('CONVEYOR_TRIGGER_JSON', None)
            module.main()
        drive = [c for c in calls if 'conveyor_drive' in c['path']]
        self.assertEqual(len(drive), 1)
        return drive[0]

    def test_cycle_without_trigger_sends_empty_body(self):
        drive = self.run_cycle_op(['api_ctl.py', 'cycle'])
        self.assertEqual(drive['body'], {})

    def test_cycle_with_argv_trigger_forwards_it(self):
        drive = self.run_cycle_op(['api_ctl.py', 'cycle', json.dumps(TRIGGER)])
        self.assertEqual(drive['body'], {'trigger': TRIGGER})

    def test_cycle_with_env_trigger_forwards_it(self):
        drive = self.run_cycle_op(['api_ctl.py', 'cycle'], env_trigger=json.dumps(TRIGGER))
        self.assertEqual(drive['body'], {'trigger': TRIGGER})


if __name__ == '__main__':
    unittest.main()
