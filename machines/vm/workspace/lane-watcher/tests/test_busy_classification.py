import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import lane_watcher as lw


class BusyClassificationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        jobs = self.root / 'jobs'
        jobs.mkdir()
        self.stamp = jobs / 'status.txt'
        self.state = self.root / 'state'
        self.spec = {'id': 'jobs', 'kind': 'jobs', 'path': str(jobs)}
        self.config = {'sources': [self.spec]}

    def watcher(self):
        return lw.Watcher(self.state, self.config, clock=lambda: 1000)

    def records(self, action):
        with (self.state / 'events.jsonl').open() as log:
            return [row for row in map(json.loads, log) if row['action'] == action]

    def write_stamp(self, text, version):
        self.stamp.write_text(text)
        os.utime(self.stamp, ns=(version, version))

    def test_busy_versions_log_once_and_ok_wakes(self):
        watcher = self.watcher()
        watcher.poll()

        for version in (200, 300):
            self.write_stamp(' \u2003STATUS\tBUSY\nseat already running\n', version)
            event, = lw.read_source(self.spec)
            self.assertEqual('build-refused', event['kind'])
            watcher.accept('jobs', [event])
            self.assertIn(lw.digest(['jobs', event]), watcher.state['seen'])
            self.assertEqual({}, watcher.state['pending'])
            watcher = self.watcher()
            watcher.poll()
            watcher.poll()

        records = self.records('refused')
        self.assertEqual([200, 300], [row['version'] for row in records])
        self.assertEqual({'jobs'}, {row['source'] for row in records})
        self.assertEqual({str(self.stamp)}, {row['path'] for row in records})
        self.assertEqual([], self.records('would-wake'))

        self.write_stamp('STATUS OK\n', 400)
        watcher.poll()
        watcher.poll()
        wake, = self.records('would-wake')
        event, = wake['events'].values()
        self.assertEqual('build-finish', event['kind'])
        self.assertEqual(400, event['version'])

    def test_seed_records_busy_but_dispatch_collects_only_a_later_ok(self):
        watcher = self.watcher()
        dispatch = watcher.grade_dispatch = Mock()
        self.write_stamp('STATUS BUSY\n', 200)
        watcher.poll()
        self.assertEqual(1, len(self.records('seed')))
        watcher.poll()
        self.write_stamp('STATUS BUSY\n', 250)
        watcher.poll()
        self.assertEqual([200, 250], [row['version'] for row in self.records('refused')])
        dispatch.supports.assert_not_called()
        dispatch.collect.assert_not_called()
        self.assertEqual({}, watcher.state['pending'])

        self.write_stamp('STATUS OK\n', 300)
        watcher.poll()
        event, = lw.read_source(self.spec)
        dispatch.collect.assert_called_once_with(
            lw.digest(['jobs', event]), dict(event, source='jobs'))
        self.assertEqual('build-finish', event['kind'])
        self.assertEqual([], self.records('would-wake'))

    def test_nonbusy_contents_and_unreadable_stamp_are_finish_candidates(self):
        for content in (b'', b'STATUS', b'BUSY STATUS', b'STATUS BUSYWORK',
                        b'STATUS OK', b'\xff'):
            with self.subTest(content=content):
                self.stamp.write_bytes(content)
                event, = lw.read_source(self.spec)
                self.assertEqual('build-finish', event['kind'])

        self.write_stamp('STATUS BUSY\n', 200)
        for error in (PermissionError(), FileNotFoundError()):
            with self.subTest(error=type(error)), patch.object(
                    lw, 'open', create=True, side_effect=error):
                event, = lw.read_source(self.spec)
                self.assertEqual('build-finish', event['kind'])

    def test_ssh_reader_classifies_with_shipped_stdlib(self):
        self.write_stamp(' ' * 300 + 'STATUS BUSY extra\n', 200)

        def execute(spec, program):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exec(program, {})
            return output.getvalue()

        with patch.object(lw, 'ssh', side_effect=execute):
            event, = lw.read_source(dict(self.spec, host='handheld-ts'))
        self.assertEqual('build-refused', event['kind'])

    def test_shadow_miss_reader_excludes_busy(self):
        job = self.stamp.parent / 'job'
        job.mkdir()
        self.stamp = job / self.stamp.name
        self.write_stamp('STATUS BUSY', 800_000_000_000)
        watermark = self.root / 'watermark'
        watermark.write_text('700')
        log = self.root / 'ring.log'
        log.write_text(f'801.000 00:00:00 REFUSED hh file {self.stamp}\n')
        spec = dict(kind='miss', watermark=str(watermark), now=1000,
                    roots=[str(job.parent)], names=['status.txt'], log=str(log), label='hh')
        self.assertEqual({'events': [], 'cutoff': 880}, lw.read_source(spec))
        self.write_stamp('STATUS OK', 810_000_000_000)
        self.assertEqual([{'kind': 'doorbell-miss', 'path': str(self.stamp),
                           'version': 810_000_000_000}], lw.read_source(spec)['events'])
