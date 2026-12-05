import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import lane_watcher as lw
import safety_net


class SelfReconcileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / 'state'
        self.receipts = self.state / 'receipts'
        self.receipts.mkdir(parents=True)
        self.hook_log = self.root / 'dispatch.jsonl'
        denial = patch('subprocess.run', side_effect=AssertionError('offline test: subprocess forbidden'))
        denial.start()
        self.addCleanup(denial.stop)

    def watcher(self, **overrides):
        config = dict(sources=[], shadow=False, hooks_transferred=True,
                      dispatch_hook_log=str(self.hook_log))
        config.update(overrides)
        reader = Mock(side_effect=AssertionError('unexpected source read'))
        return lw.Watcher(self.state, config, reader=reader, clock=lambda: 1794974400)

    def receipt(self, batch_id, batch_ids=None, status='claimed'):
        path = self.receipts / (batch_id + '.json')
        path.write_text(json.dumps(dict(status=status, batch_ids=batch_ids or [batch_id])))
        return path

    def wake(self, *batch_ids):
        entry = dict(outcome='wake', payload=dict(batch_ids=list(batch_ids)))
        self.hook_log.write_text(json.dumps(entry) + '\n')

    def events(self):
        path = self.state / 'events.jsonl'
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines()]

    def test_poll_reconciles_woken_claimed_receipt(self):
        path = self.receipts / 'one.json'
        path.write_bytes(b'{ "status" : "claimed", "batch_ids": ["one"],\r\n'
                         b'  "timestamp": 1794974400.123456789 }\r\n')
        self.wake('one')

        watcher = self.watcher()
        watcher.poll()
        self.assertEqual('delivered', json.loads(path.read_bytes())['status'])
        self.assertEqual(b'{ "status" : "delivered", "batch_ids": ["one"],\r\n'
                         b'  "timestamp": 1794974400.123456789 }\r\n', path.read_bytes())
        watcher.poll()
        self.assertEqual([dict(action='receipt-reconcile', acked=1, left_claimed=0,
                               time=1794974400)], self.events())

    def test_unwoken_batch_stays_claimed_and_safety_net_flags_it(self):
        path = self.receipt('one')
        self.wake('other')

        self.watcher().poll()

        self.assertEqual('claimed', json.loads(path.read_bytes())['status'])
        self.assertIn('wake delivery uncertain; reconcile batch one',
                      safety_net.inspect(self.state, now=1794974400))
        self.assertEqual([dict(action='receipt-reconcile', acked=0, left_claimed=1,
                               time=1794974400)], self.events())

    def test_burst_receipts_all_delivered(self):
        batch_ids = ['one', 'two', 'three']
        paths = [self.receipt(batch_id, batch_ids) for batch_id in batch_ids]
        self.wake(*batch_ids)

        self.watcher().poll()

        for path in paths:
            with self.subTest(batch=path.stem):
                self.assertEqual('delivered', json.loads(path.read_bytes())['status'])
        self.assertEqual([dict(action='receipt-reconcile', acked=3, left_claimed=0,
                               time=1794974400)], self.events())

    def test_no_claimed_receipts_never_opens_hook_log(self):
        self.receipt('one', status='delivered')
        self.hook_log.mkdir()

        self.watcher().poll()

        self.assertEqual([], self.events())

    def test_reconcile_failure_does_not_break_poll(self):
        path = self.receipt('one')
        self.hook_log.mkdir()
        state_path = self.state / 'state.json'
        before = (b'{ "version": 1, "pending": {}, "sources": {}, "seen": {},'
                  b' "schedule": {}, "grades_only": false }\n')
        state_path.write_bytes(before)

        self.watcher().poll()

        self.assertEqual('claimed', json.loads(path.read_bytes())['status'])
        self.assertEqual(before, state_path.read_bytes())
        self.assertEqual([dict(action='receipt-reconcile-failed', error='IsADirectoryError',
                               time=1794974400)], self.events())
        self.assertTrue((self.state / 'heartbeat.json').is_file())

    def test_shadow_and_pretransfer_modes_are_noops(self):
        path = self.receipt('one')
        before = path.read_bytes()
        self.wake('one')
        for overrides in (dict(shadow=True), dict(hooks_transferred=False)):
            with self.subTest(**overrides):
                with patch('ack_reconcile.receipt_paths') as receipt_paths:
                    self.watcher(**overrides).poll()
                receipt_paths.assert_not_called()
                self.assertEqual(before, path.read_bytes())
                self.assertEqual([], self.events())


if __name__ == '__main__':
    unittest.main()
