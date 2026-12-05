import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch

import lane_watcher as lw


class WatcherCoreExpansionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state_dir = self.root / 'state'
        self.state_file = self.state_dir / 'state.json'
        self.now = 1000
        commands = patch.object(lw.subprocess, 'run', side_effect=AssertionError('offline fixture'))
        run = commands.start()
        self.addCleanup(commands.stop)
        self.addCleanup(run.assert_not_called)

    def watcher(self, reader=lw.read_source, **config):
        return lw.Watcher(self.state_dir, {'sources': [], **config},
                          reader=reader, clock=lambda: self.now)

    def write_rollout(self, name, mtime, *rows):
        path = self.root / name
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
        os.utime(path, (mtime, mtime))
        return path

    def pool_reading(self, percent):
        return {'payload': {'rate_limits': {'primary': {'used_percent': percent}}}}

    def test_pool_uses_last_reading_in_newest_rollout(self):
        newest = self.write_rollout('a-new.jsonl', 200, self.pool_reading(22),
                                    self.pool_reading(37), {'type': 'other'})
        self.write_rollout('z-old.jsonl', 100, self.pool_reading(18))

        self.assertEqual({'used_percent': 37, 'path': str(newest), 'mtime': 200},
                         lw.read_source({'kind': 'pool', 'path': str(self.root)}))

    def test_pool_rejects_invalid_final_reading_in_newest_rollout(self):
        self.write_rollout('old.jsonl', 100, self.pool_reading(18))
        self.write_rollout('new.jsonl', 200, self.pool_reading(37), self.pool_reading(101))

        with self.assertRaisesRegex(ValueError, '^newest rollout lacks a valid pool reading$'):
            lw.read_source({'kind': 'pool', 'path': str(self.root)})

    def test_pool_rejects_newest_rollout_without_a_reading(self):
        self.write_rollout('old.jsonl', 100, self.pool_reading(18))
        self.write_rollout('new.jsonl', 200, {'type': 'other'})

        with self.assertRaisesRegex(ValueError, '^newest rollout lacks a valid pool reading$'):
            lw.read_source({'kind': 'pool', 'path': str(self.root)})

    def test_missing_alert_is_optional_only_with_existing_parent(self):
        alert = self.root / 'doorbell' / 'alert.log'
        spec = {'kind': 'alert', 'path': str(alert)}
        alert.parent.mkdir()

        self.assertEqual([], lw.read_source(spec))
        alert.parent.rmdir()
        with self.assertRaises(FileNotFoundError) as raised:
            lw.read_source(spec)
        self.assertEqual(str(alert.parent), raised.exception.filename)

    def test_restart_publishes_saved_batch_before_reading_new_work(self):
        source = {'id': 'jobs', 'kind': 'jobs'}
        queued = [dict(kind='build-finish', path=f'job-{i}/status.txt', version=1)
                  for i in (1, 2)]
        fresh = dict(kind='build-finish', path='job-3/status.txt', version=1)
        first = self.watcher()
        first.accept(source['id'], [])
        first.accept(source['id'], queued)

        saved_events = {lw.digest([source['id'], event]): dict(event, source=source['id'])
                        for event in queued}
        new_events = {lw.digest([source['id'], fresh]): dict(fresh, source=source['id'])}
        saved_id = hashlib.sha256(json.dumps(sorted(saved_events)).encode()).hexdigest()
        new_id = hashlib.sha256(json.dumps(sorted(new_events)).encode()).hexdigest()
        outbox = self.state_dir / 'outbox'

        def batches():
            return {path.stem: json.loads(path.read_text()) for path in outbox.glob('*.json')}

        self.assertEqual(saved_events, json.loads(self.state_file.read_bytes())['pending'])
        self.assertEqual({}, batches())
        snapshots = []

        def read(spec):
            snapshots.append(batches())
            return [fresh]

        reader = Mock(side_effect=read)
        restarted = self.watcher(reader=reader, sources=[source], shadow=False,
                                 hooks_transferred=True)
        self.assertEqual(saved_events, restarted.state['pending'])
        restarted.poll()

        reader.assert_called_once_with(source)
        self.assertEqual(1, len(snapshots))
        self.assertEqual({saved_id}, snapshots[0].keys())
        self.assertEqual(saved_events, snapshots[0][saved_id]['events'])
        published = batches()
        self.assertEqual({saved_id, new_id}, published.keys())
        for batch_id, events in ((saved_id, saved_events), (new_id, new_events)):
            self.assertEqual(batch_id, published[batch_id]['id'])
            self.assertEqual(events, published[batch_id]['events'])
        self.assertEqual({}, json.loads(self.state_file.read_bytes())['pending'])

    def test_shadow_miss_failure_at_interval_keeps_cutoff_until_next_poll(self):
        job = self.root / 'jobs' / 'job'
        job.mkdir(parents=True)
        watermark = self.root / 'watermark'
        watermark.write_text('800\n')
        ring_log = self.root / 'ring.log'
        ring_log.write_text('')
        spec = dict(id='miss', kind='miss', interval=30, watermark=str(watermark),
                    roots=[str(job.parent)], names=['status.txt'], log=str(ring_log), label='hh')
        reader = Mock(side_effect=lw.read_source)
        watcher = self.watcher(sources=[spec], reader=reader, shadow=True)
        watcher.poll()
        reader.assert_called_once_with(dict(spec, now=1000))
        saved = self.state_file.read_bytes()
        self.assertEqual(880, json.loads(saved)['sources']['miss']['cutoff'])
        self.assertEqual(1000, json.loads(saved)['schedule']['miss'])

        self.now = 1029
        watcher.poll()
        self.assertEqual(1, reader.call_count)

        self.now = 1030
        reader.reset_mock()
        reader.side_effect = OSError('fixture source unavailable')
        retry_clock = Mock()
        retry_clock.monotonic.side_effect = [0, 0, 2, 2, 5]
        with patch.object(lw, 'time', retry_clock):
            watcher.poll()
        self.assertEqual([call(dict(spec, now=1030, since=880))] * 3, reader.call_args_list)
        self.assertEqual([call(2), call(3)], retry_clock.sleep.call_args_list)
        self.assertEqual(saved, self.state_file.read_bytes())
        streak_file = self.state_dir / 'fail-streaks.json'
        self.assertEqual({'miss': 1}, json.loads(streak_file.read_bytes()))

        finish = job / 'status.txt'
        finish.write_text('OK')
        os.utime(finish, (890, 890))
        self.now = 1031
        reader.reset_mock()
        reader.side_effect = lw.read_source
        watcher.poll()

        reader.assert_called_once_with(dict(spec, now=1031, since=880))
        recovered = json.loads(self.state_file.read_bytes())
        self.assertEqual(911, recovered['sources']['miss']['cutoff'])
        self.assertEqual(1031, recovered['schedule']['miss'])
        self.assertEqual({'miss': 0}, json.loads(streak_file.read_bytes()))
        self.assertEqual('800\n', watermark.read_text())
        records = [json.loads(line) for line in
                   (self.state_dir / 'events.jsonl').read_text().splitlines()]
        events = [event for record in records if record['action'] == 'would-wake'
                  for event in record['events'].values()]
        self.assertEqual([dict(kind='doorbell-miss', path=str(finish),
                               version=finish.stat().st_mtime_ns, source='miss')], events)

    def test_grade_dispatch_requires_every_ownership_prerequisite(self):
        enabled = dict(grade_dispatch={'enabled': True}, shadow=False, cutover=True,
                       hooks_transferred=True, fix_route={'enabled': False})
        with patch('grade_dispatcher.GradeDispatcher', autospec=True) as dispatcher, \
             patch('fix_router.FixRouter', autospec=True) as fix_router:
            for gate, withdrawn in [('grade_dispatch', {'enabled': False}), ('shadow', True),
                                    ('cutover', False), ('hooks_transferred', False)]:
                with self.subTest(gate=gate):
                    self.assertIsNone(self.watcher(**dict(enabled, **{gate: withdrawn})).grade_dispatch)
                    dispatcher.assert_not_called()

            watcher = self.watcher(**enabled)
            dispatcher.assert_called_once_with(watcher)
            self.assertIs(dispatcher.return_value, watcher.grade_dispatch)
            fix_router.assert_not_called()

    def test_unsupported_state_version_requires_repair_and_keeps_bytes(self):
        self.state_dir.mkdir()
        unsupported = b'{ "version": 99, "sources": {}, "seen": {}, "pending": {} }\n'
        self.state_file.write_bytes(unsupported)

        with self.assertRaisesRegex(ValueError, '^unsupported state version; operator repair required$'):
            self.watcher()
        self.assertEqual(unsupported, self.state_file.read_bytes())

    def test_invalid_fail_streak_sidecar_loads_empty_and_keeps_main_state(self):
        original = self.watcher()
        original.accept('jobs', [dict(kind='build-finish', path='job/status.txt', version=1)])
        saved = self.state_file.read_bytes()
        (self.state_dir / 'fail-streaks.json').write_text('{')

        restarted = self.watcher()

        self.assertEqual({}, restarted.fail_streaks)
        self.assertEqual(original.state, restarted.state)
        self.assertEqual(saved, self.state_file.read_bytes())
