import concurrent.futures
import contextlib
import datetime as dt
import io
import itertools
import json
import os
from pathlib import Path
import stat
import tempfile
import textwrap
import threading
import unittest
from unittest.mock import patch

import lane_watcher as lw


class WatcherCoreRemainderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state = self.root / 'state'
        self.now = 1000

    def watcher(self, sources=(), **options):
        return lw.Watcher(self.state, dict(sources=list(sources), **options),
                          clock=lambda: self.now)

    def read_log(self):
        path = self.state / 'events.jsonl'
        return [json.loads(line) for line in path.read_text().splitlines()]

    def wakes(self):
        return [event for row in self.read_log() if row['action'] == 'would-wake'
                for event in row['events'].values()]

    def miss_fixture(self):
        root = self.root / 'jobs'
        finish = root / 'job' / 'status.txt'
        finish.parent.mkdir(parents=True)
        finish.write_text('OK')
        os.utime(finish, (800, 800))
        watermark = self.root / 'watermark'
        watermark.write_text('700')
        log = self.root / 'ring.log'
        log.touch()
        return dict(id='miss', kind='miss', roots=[str(root)], names=['status.txt'],
                    watermark=str(watermark), log=str(log), label='hh'), finish

    def test_active_miss_survives_lost_transport_once(self):
        spec, finish = self.miss_fixture()
        checker = self.root / 'checker.py'
        checker.write_text(textwrap.dedent('''
            import argparse
            from pathlib import Path

            parser = argparse.ArgumentParser()
            for name in ('label', 'root', 'names', 'log', 'state'):
                parser.add_argument('--' + name, required=True)
            args = parser.parse_args()
            state = Path(args.state)
            finish = Path(args.root) / 'job' / args.names
            missed = float(state.read_text()) < finish.stat().st_mtime <= 880
            state.write_text('880')
            if missed:
                print(f'MISS {args.label} job {finish}')
            print(f'CHECKED {int(missed)} MISSES {int(missed)}')
        '''))
        spec.update(checker=str(checker), host='handheld-ts')
        transports = 0

        def transport(source, program):
            nonlocal transports
            self.assertEqual('handheld-ts', source['host'])
            transports += 1
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exec(program, {})
            if transports == 1:
                raise OSError('connection lost after watermark advanced')
            return output.getvalue()

        with patch.object(lw, 'ssh', side_effect=transport):
            watcher = self.watcher([spec], shadow=False)
            watcher.accept('miss', [])
            watcher.poll()
            self.assertEqual(880, float(Path(spec['watermark']).read_text()))
            self.assertEqual({}, watcher.state['pending'])
            watcher = self.watcher([spec], shadow=False)
            watcher.poll()
            pending = watcher.state['pending']
            self.assertEqual([f'MISS hh job {finish}'], [e['path'] for e in pending.values()])
            watcher.config['hooks_transferred'] = True
            watcher.flush()
            watcher = self.watcher([spec], shadow=False, hooks_transferred=True)
            watcher.poll()
            watcher.poll()
        batches = list((self.state / 'outbox').glob('*.json'))
        self.assertEqual(1, len(batches))
        self.assertEqual(pending, json.loads(batches[0].read_text())['events'])
        self.assertEqual({}, watcher.state['pending'])
        self.assertEqual(4, transports)

    def test_first_shadow_check_queues_miss_against_existing_watermark(self):
        spec, finish = self.miss_fixture()
        self.watcher([spec]).poll()
        self.watcher([spec]).poll()
        self.assertEqual([dict(kind='doorbell-miss', path=str(finish), source='miss',
                               version=finish.stat().st_mtime_ns)], self.wakes())
        self.assertEqual('700', Path(spec['watermark']).read_text())

    def test_ring_covers_its_version_across_both_logs(self):
        spec, finish = self.miss_fixture()
        log = Path(spec['log'])
        log.with_suffix('.log.1').write_text(f'801.000 00:13:21 RING hh file {finish} (found on add)\n')
        log.write_text(f'799.000 00:13:19 RING hh file {finish}\n')
        spec['now'] = self.now
        self.assertEqual([], lw.read_local(spec)['events'])
        finish.write_text('updated')
        os.utime(finish, ns=(801_000_000_001, 801_000_000_001))
        self.assertEqual([dict(kind='doorbell-miss', path=str(finish),
                               version=finish.stat().st_mtime_ns)], lw.read_local(spec)['events'])

    def test_heartbeat_advances_while_a_source_is_still_running(self):
        slow_started = threading.Event()
        release_slow = threading.Event()
        mid_beat = threading.Event()
        beats = []
        ticks = itertools.count(self.now)
        path = self.root / 'optional-alert'

        def reader(spec):
            if spec['id'] == 'slow':
                slow_started.set()
                if not release_slow.wait(5):
                    raise AssertionError('test did not release slow reader')
            elif not slow_started.wait(5):
                raise AssertionError('slow reader did not start')
            return lw.read_local(spec)

        sources = [dict(id=name, kind='alert', path=str(path)) for name in ('slow', 'fast')]
        watcher = lw.Watcher(self.state, {'sources': sources}, reader=reader,
                             clock=lambda: next(ticks))
        original = watcher.write_heartbeat

        def beat():
            original()
            beats.append(json.loads((self.state / 'heartbeat.json').read_text())['time'])
            if len(beats) > 1:
                mid_beat.set()

        with patch.object(watcher, 'write_heartbeat', side_effect=beat), \
             concurrent.futures.ThreadPoolExecutor(1) as worker:
            poll = worker.submit(watcher.poll)
            try:
                observed = mid_beat.wait(2)
            finally:
                release_slow.set()
            poll.result(timeout=5)
        self.assertTrue(observed)
        self.assertTrue(any(beats[0] < stamp < beats[-1] for stamp in beats[1:-1]))

    def test_record_completion_survives_failed_grade_and_quiet_probes(self):
        conveyor = self.root / 'conveyor'
        conveyor.mkdir()
        source = dict(id='conveyor', kind='conveyor', path=str(conveyor))
        record = dict(package_id='package', state='grading', awaiting_five=True,
                      machine='handheld', updated_at=10, work_dir='/build',
                      grade_folder='/grade', work_orders={'grade': {'work_dir': '/grade'}})
        path = conveyor / 'package.json'
        probe_beats = []

        def reader(spec):
            if spec['kind'] == 'conveyor':
                return lw.read_local(spec)
            probe_beats.append(json.loads((self.state / 'heartbeat.json').read_text())['time'])
            self.now += 45
            raise FileNotFoundError(spec['path'])

        watcher = self.watcher([source])
        watcher.reader = reader
        watcher.poll()
        path.write_text(json.dumps(record))
        watcher.poll()
        record.update(updated_at=20)
        path.write_text(json.dumps(record))
        watcher.poll()
        self.assertEqual([dict(kind='grade-complete', path='package', source='conveyor',
                               version=10)], self.wakes())
        self.assertEqual([1000, 1045, 1090, 1135], probe_beats)

    def test_restock_uses_pool_sample_time_even_with_later_rollout_writes(self):
        self.now = dt.datetime(2026, 11, 19, 17, tzinfo=dt.timezone.utc).timestamp()

        def write_pool(name, percent, timestamp, mtime):
            pool = self.root / name
            pool.mkdir(exist_ok=True)
            rollout = pool / 'rollout.jsonl'
            sample = {'timestamp': timestamp,
                      'payload': {'rate_limits': {'primary': {'used_percent': percent}}}}
            unrelated = {'timestamp': '2026-11-19T16:59:59Z', 'type': 'unrelated'}
            rollout.write_text(json.dumps(sample) + '\n' + json.dumps(unrelated) + '\n')
            os.utime(rollout, (mtime, mtime))
            return dict(kind='pool', path=str(pool))

        old = write_pool('handheld', 55, '2026-11-19T16:00:00Z', 30)
        new = write_pool('pc', 62, '2026-11-19T16:30:00Z', 20)
        allowance = self.root / 'allowance.json'
        allowance.write_text(json.dumps(dict(date='2026-11-19', day_start_used=50,
                                             global_daily_cap=12, points_sub_budget=12)))
        watcher = self.watcher(shadow=False, restock_enabled=True, cutover=True, pools=[old, new],
                               allowance=dict(kind='json', path=str(allowance)))
        calls, admissions = [], []
        for timestamp in ('2026-11-19T16:00:00Z', None):
            write_pool('handheld', 55, timestamp, 30)
            admissions.append(watcher.restock(lambda *args: calls.append(args)))
            self.now += 61
        self.assertEqual([False, False], admissions)
        self.assertEqual([], calls)
        readings = [row for row in self.read_log() if row['action'] == 'pool-reading']
        self.assertEqual(['daily-cap'] * 2, [row['decision'] for row in readings])
        self.assertEqual([62, 62], [row['used_percent'] for row in readings])

    def test_missing_seen_refuses_startup_without_heartbeat(self):
        self.state.mkdir()
        broken = dict(version=1, sources={}, pending={}, schedule={}, grades_only=False)
        state_file = self.state / 'state.json'
        state_file.write_text(json.dumps(broken))
        with self.assertRaisesRegex(ValueError, 'operator repair required'):
            self.watcher().poll()
        self.assertFalse((self.state / 'heartbeat.json').exists())
        self.assertEqual(broken, json.loads(state_file.read_text()))

    def test_bad_streak_sidecar_recovers_and_records_source_failure(self):
        self.state.mkdir()
        sidecar = self.state / 'fail-streaks.json'
        sidecar.write_text('[]')
        source = dict(id='conveyor', kind='conveyor', path=str(self.root / 'missing'))
        watcher = self.watcher([source])
        watcher.poll()
        self.assertEqual({'conveyor': 1}, json.loads(sidecar.read_text()))
        self.assertEqual(['fail-streaks-recovered', 'source-unreadable'],
                         [row['action'] for row in self.read_log()])

    def test_flush_syncs_outbox_and_parent_before_clearing_pending(self):
        watcher = self.watcher(shadow=False, hooks_transferred=True)
        watcher.accept('jobs', [])
        watcher.accept('jobs', [dict(kind='build-finish', path='/job/status.txt', version=1)])
        original_sync = os.fsync
        original_replace = os.replace
        steps = []

        def replace(source, target):
            steps.append(('publish', Path(target)))
            return original_replace(source, target)

        def sync(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                steps.append(('sync', Path(os.readlink(f'/proc/self/fd/{fd}'))))
            return original_sync(fd)

        with patch.object(lw.os, 'replace', side_effect=replace), \
             patch.object(lw.os, 'fsync', side_effect=sync):
            watcher.flush()
        (batch,) = (self.state / 'outbox').glob('*.json')
        self.assertEqual([('publish', batch), ('sync', batch.parent), ('sync', self.state),
                          ('publish', self.state / 'state.json'), ('sync', self.state)], steps)
        self.assertEqual({}, json.loads((self.state / 'state.json').read_text())['pending'])

    def test_listener_interval_survives_restart_without_event_acceptance(self):
        path = self.root / 'listener.json'
        path.write_text(json.dumps(dict(seeded=True, processed={'ring': 1})))
        source = dict(id='listener', kind='listener', path=str(path), interval=30)
        self.watcher([source]).poll()
        self.now += 1
        self.watcher([source]).poll()
        self.assertEqual(1, len(self.read_log()))
        self.now += 29
        watcher = self.watcher([source])
        watcher.poll()
        self.assertEqual(['listener-observed', 'listener-observed'],
                         [row['action'] for row in self.read_log()])
        self.assertEqual({}, watcher.state['sources'])

    def test_successful_polls_break_main_failure_streak(self):
        path = self.root / 'config.json'
        path.write_text(json.dumps(dict(sources=[])))
        argv = ['lane_watcher.py', '--config', str(path), '--state-dir', str(self.state),
                '--follow']
        outcomes = [OSError(), None, OSError(), None, OSError()]
        streaks = []

        def pace(seconds):
            streaks.append(json.loads((self.state / 'fail-streaks.json').read_text())['poll'])
            if len(streaks) == len(outcomes):
                raise SystemExit(0)

        with patch('sys.argv', argv), patch.object(lw.os, 'umask'), \
             patch.object(lw.Watcher, 'reconcile_receipts', side_effect=outcomes), \
             patch.object(lw.time, 'sleep', side_effect=pace), self.assertRaises(SystemExit):
            lw.main()
        self.assertEqual([1, 0, 1, 0, 1], streaks)
