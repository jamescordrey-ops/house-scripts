import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import lane_watcher as lw


class WatcherRecordIsolationTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        self.source = {'id': 'conveyor', 'kind': 'conveyor', 'path': fixture.name}
        self.healthy = self.record('healthy')

    def record(self, package='malformed', **fields):
        return dict({
            'package_id': package, 'state': 'grade-complete', 'updated_at': 1000,
            'work_dir': '/fixture/build', 'machine': 'pc',
        }, **fields)

    def write(self, name, record):
        (self.root / name).write_text(json.dumps(record))

    def assert_reader_parks(self, orders, reason):
        self.write('01-bad.json', self.record(work_orders=orders))
        self.write('02-healthy.json', self.healthy)
        records = lw.read_local(self.source)
        self.assertEqual([self.healthy], records)
        self.assertEqual([{'file': '01-bad.json', 'reason': reason}], records.parks)

    def test_reader_parks_null_work_orders(self):
        self.assert_reader_parks(None, 'work_orders must be an object')

    def test_reader_parks_list_work_orders(self):
        self.assert_reader_parks([], 'work_orders must be an object')

    def test_reader_parks_string_grade_order(self):
        self.assert_reader_parks({'grade': 'ready'}, 'work_orders.grade must be an object')

    def test_reader_parks_bad_scalar_and_build_shapes(self):
        malformed = [
            ([], 'record must be an object'),
            (self.record(package_id=[]), 'package_id must be a nonempty string without NUL'),
            (self.record(state=4), 'state must be a nonempty string without NUL'),
            (self.record(work_dir=None), 'work_dir must be a nonempty string without NUL'),
            (self.record(machine='other'), 'machine must be handheld or pc'),
            (self.record(updated_at=True), 'updated_at must be a finite number'),
            (self.record(updated_at=10**400), 'updated_at must be a finite number'),
            (self.record(work_orders={'build': []}), 'work_orders.build must be an object'),
        ]
        expected_parks = []
        for index, (record, reason) in enumerate(malformed):
            name = f'bad-{index}.json'
            self.write(name, record)
            expected_parks.append({'file': name, 'reason': reason})
        self.write('healthy.json', self.healthy)
        records = lw.read_local(self.source)
        self.assertEqual([self.healthy], records)
        self.assertEqual(expected_parks, records.parks)

    def assert_poll_completes(self, watcher, park, relay):
        with patch.object(watcher, 'flush', wraps=watcher.flush) as flush:
            watcher.poll()
        watcher.grade_dispatch.drain.assert_called_once_with([self.healthy])
        self.assertEqual([self.healthy], watcher.records)
        self.assertEqual(2, flush.call_count)
        rows = [json.loads(line) for line in
                (watcher.directory / 'events.jsonl').read_text().splitlines()]
        self.assertEqual([park], [row for row in rows
                                 if row['action'] == 'conveyor-record-skipped'])
        wakes = [row for row in rows if row['action'] == 'would-wake']
        self.assertEqual(1, len(wakes))
        self.assertCountEqual([
            {'kind': 'grade-complete', 'path': 'healthy', 'version': 1000, 'source': 'conveyor'},
            {'kind': 'six-relay', 'path': '7', 'version': 7, 'source': relay['id']},
        ], list(wakes[0]['events'].values()))
        self.assertEqual({}, watcher.state['pending'])
        self.assertTrue(any(row['action'] == 'would-restock' for row in rows))
        self.assertEqual({'time': 1000, 'shadow': True, 'pending': 0},
                         json.loads((watcher.directory / 'heartbeat.json').read_text()))

    def exercise_poll(self, reader, source, seed_fixture, park):
        relay = {'id': 'relay', 'kind': 'relay'}
        comments = []
        watcher = lw.Watcher(self.root / 'state', {'sources': [source, relay],
                                                   'mechanical': True, 'cycle_seconds': 0},
                             reader=lambda spec: comments if spec == relay else reader(spec),
                             clock=lambda: 1000)
        watcher.poll()
        seed_fixture()
        comments.append({'id': 7, 'slug': 'chatgpt-codex-connector'})
        watcher.grade_dispatch = Mock()
        watcher.grade_dispatch.supports.return_value = False
        self.assert_poll_completes(watcher, dict(park, time=1000, source='conveyor',
                                               action='conveyor-record-skipped'), relay)

    def test_poll_keeps_read_boundary_park_across_remote_transport(self):
        def add_records():
            self.write('01-bad.json', self.record(work_orders=None))
            self.write('02-healthy.json', self.healthy)

        def run_reader_program(spec, program):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exec(program, {})
            return output.getvalue()

        with patch.object(lw, 'ssh', side_effect=run_reader_program):
            self.exercise_poll(lw.read_source, dict(self.source, host='thinkcentre-ts'),
                               add_records, {'file': '01-bad.json',
                                             'reason': 'work_orders must be an object'})

    def test_poll_parks_record_that_bypasses_reader_validation(self):
        records = []

        def add_records():
            records.extend([self.record(work_orders=None), self.healthy])

        self.exercise_poll(lambda spec: records, self.source, add_records,
                           {'package_id': 'malformed', 'reason': 'work_orders must be an object'})
