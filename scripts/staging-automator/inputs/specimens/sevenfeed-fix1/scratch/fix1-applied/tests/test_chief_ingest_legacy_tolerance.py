"""Offline fixtures for bounded and legacy chief collection with historical items."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import conveyor
from conveyor import chief_ingest as lane


class ChiefIngestLegacyTolerance(unittest.TestCase):
    pair = ('handheld', 'seven')
    key = 'seven'

    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        parent = self.root / 'var' / 'home'
        parent.mkdir(parents=True)
        alias = self.root / 'home'
        alias.symlink_to(parent, target_is_directory=True)
        self.home = alias / 'bazzite' / 'chief-seven'
        self.home.mkdir(parents=True)
        self.state = self.home / 'state-seven.json'
        self.state.write_text('{"last_reading": 42.0, "attributed": 2.0, "running": []}\n')
        self.launches = self.home / 'launches.jsonl'
        self.launches.write_bytes(b'')
        fixture = patch.dict(lane.HOMES, {self.pair: (str(self.home), self.key)})
        fixture.start()
        self.addCleanup(fixture.stop)

    def report(self, slug, first_line):
        path = self.home / slug / 'CHIEF-REPORT.md'
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(first_line + b'\nSynthetic fixture body\n')
        return str(path)

    def launch(self, slug, number, *, historical=False):
        row = dict(chief=self.key, dir=str(self.home / slug), seat=2,
                   unit=f'chief-{self.key}-s2-20261117-1234{number:02d}',
                   ts=100.0 + number, pool_at_launch=42.0, model='gpt-6.2-sol')
        if not historical:
            row['sandbox'] = 'workspace-write'
        return row

    def write_launches(self, rows):
        with self.launches.open('wb') as f:
            for row in rows:
                if isinstance(row, bytes):
                    f.write(row + b'\n')
                else:
                    f.write(json.dumps(row).encode() + b'\n')

    def collect(self, *, bounded=True):
        query = {'op': 'chief-stream-read', 'machine': self.pair[0], 'chief': self.pair[1]}
        if bounded:
            return lane.bounded_lane_operation(dict(query, bounded=True))
        return lane.lane_operation(query)

    def snapshot(self, *, bounded=True):
        result = self.collect(bounded=bounded)
        self.assertIn('snapshot', result)
        return result['snapshot']

    def mixed(self):
        good = {
            self.report('ready', b'STREAM ready: COMPLETE'): 'COMPLETE',
            self.report('paused', b'STREAM paused: BLOCKED'): 'BLOCKED',
        }
        historical = sorted([
            self.report('old-period', b'STREAM old-period: COMPLETE.'),
            self.report('old-freeform', b'An older status note from before the stream format'),
        ])
        current = [self.launch('ready', 2), self.launch('paused', 4)]
        self.write_launches([self.launch('old-period', 1, historical=True),
                             current[0], b'', self.launch('old-freeform', 3, historical=True),
                             current[1]])
        return good, current, {'reports': historical, 'launches': [1, 4]}

    def test_bounded_mixed_reports_skips_only_nonoperative_first_lines(self):
        good, _, skipped = self.mixed()
        snap = self.snapshot()
        self.assertEqual({r['path']: r['status'] for r in snap['reports']}, good)
        self.assertEqual(snap['skipped']['reports'], skipped['reports'])
        self.assertTrue(all(str(self.root / 'home') in path for path in snap['skipped']['reports']))

    def test_bounded_mixed_launches_report_physical_line_numbers(self):
        _, current, skipped = self.mixed()
        snap = self.snapshot()
        self.assertEqual(snap['launches'], current)
        self.assertEqual(snap['skipped']['launches'], skipped['launches'])
        validated = lane._rows(snap, str(self.home), self.key)
        self.assertEqual(set(validated['launches']), {r['unit'] for r in current})
        self.assertNotIn('skipped', validated)

    def test_legacy_only_home_has_empty_operative_inputs_but_is_available(self):
        old = sorted([self.report('old-a', b'STREAM old-a: COMPLETE.'),
                      self.report('old-b', b'Prior format commentary')])
        self.write_launches([self.launch('old-a', 1, historical=True),
                             self.launch('old-b', 2, historical=True)])
        for bounded in (True, False):
            with self.subTest(bounded=bounded):
                snap = self.snapshot(bounded=bounded)
                self.assertEqual(snap['reports'], [])
                self.assertEqual(snap['launches'], [])
                self.assertEqual(snap['skipped'], {'reports': old, 'launches': [1, 2]})
                validated = lane._rows(snap, str(self.home), self.key)
                self.assertEqual((validated['reports'], validated['launches']), ({}, {}))

    def test_malformed_launches_still_make_home_unavailable(self):
        self.report('ready', b'STREAM ready: COMPLETE')
        current = self.launch('ready', 1)
        historical = self.launch('old', 2, historical=True)
        cases = {
            'corrupt JSON': b'{',
            'invalid UTF-8': b'{"model":"\xff"}',
            'not an object': ['not', 'an', 'object'],
            'missing required besides sandbox': {k: v for k, v in historical.items() if k != 'ts'},
            'invalid sandbox': dict(current, sandbox='none'),
            'wrong typed operative seat': dict(current, seat='2'),
            'wrong typed historical seat': dict(historical, seat='2'),
            'mismatched historical chief': dict(historical, chief='other'),
            'malformed historical unit': dict(historical, unit='incorrect'),
            'bad historical model': dict(historical, model='not a model'),
            'duplicate JSON object key': b'{"seat":2,' + json.dumps(historical).encode()[1:],
        }
        for name, row in cases.items():
            self.write_launches([current, row])
            for bounded in (True, False):
                with self.subTest(name=name, bounded=bounded):
                    self.assertEqual(self.collect(bounded=bounded), {'unavailable': True})

    def test_undecodable_report_still_makes_home_unavailable(self):
        self.report('ready', b'STREAM ready: COMPLETE')
        self.report('undecodable', b'\xff')
        for bounded in (True, False):
            with self.subTest(bounded=bounded):
                self.assertEqual(self.collect(bounded=bounded), {'unavailable': True})

    def test_legacy_and_bounded_snapshots_agree_over_mixed_fixture(self):
        _, _, skipped = self.mixed()
        bounded = self.snapshot()
        legacy = self.snapshot(bounded=False)
        for key in ('launches', 'reports', 'skipped'):
            self.assertEqual(legacy[key], bounded[key])
        self.assertEqual(legacy['skipped'], skipped)

    def test_repeated_mixed_snapshot_stays_stable_and_marks_hash_whole_files(self):
        self.mixed()
        first = self.snapshot()
        second = self.snapshot()
        self.assertEqual(first, second)
        for name, path in (('state_mark', self.state), ('launches_mark', self.launches)):
            raw = path.read_bytes()
            self.assertEqual(first[name], [path.stat().st_mtime_ns, len(raw),
                                           hashlib.sha256(raw).hexdigest()])
        no_diagnostic_metadata = {key: value for key, value in first.items() if key != 'skipped'}
        self.assertEqual(conveyor._chief_observation(first, *self.pair),
                         conveyor._chief_observation(no_diagnostic_metadata, *self.pair))
        validated = lane._rows(first, str(self.home), self.key)
        self.assertEqual(validated['state_mark'], first['state_mark'])
        self.assertEqual(validated['launches_mark'], first['launches_mark'])

    def test_shadow_diagnostics_exclude_legacy_only_streams_and_do_not_write(self):
        _, _, skipped = self.mixed()
        queue = self.root / 'queue'
        queue.mkdir()
        operator = self.root / 'operator'
        operator.mkdir(mode=0o700)
        receipt_bytes = b'{"schema":1,"receipts":[]}'
        receipt_path = operator / 'receipts.json'
        receipt_path.write_bytes(receipt_bytes)
        receipt_path.chmod(0o600)
        profile = {'ingest': 'shadow', 'offer': 'disabled', 'homes': (self.pair,),
                   'policy': hashlib.sha256(receipt_bytes).hexdigest()}
        packages, errors, reads = [], {}, []

        def transport(request):
            self.assertEqual(request['op'], 'chief-stream-read')
            self.assertEqual((request['machine'], request['chief']), self.pair)
            self.assertIs(request['bounded'], True)
            reads.append(request)
            return lane.bounded_lane_operation(request)

        with patch.object(conveyor, 'ROOT', queue), \
                patch.object(conveyor, 'CHIEF_OPERATOR_ROOT', operator):
            result, = conveyor.run_chief_rollout(packages, errors, profile=profile,
                                                 transport=transport, now=100)
        self.assertEqual(result['home'], 'handheld-seven')
        self.assertEqual(result['records'], {'chief-stream-seven-ready': 'built',
                                             'chief-stream-seven-paused': 'blocked'})
        self.assertEqual(result['rings'], [])
        self.assertEqual(result['unqualified'], 2)
        self.assertEqual(result['skipped'], skipped)
        self.assertEqual(result['skipped_counts'], {'reports': 2, 'launches': 2})
        self.assertTrue(reads)
        self.assertEqual(packages, [])
        self.assertEqual(errors, {})
        self.assertEqual(list(queue.iterdir()), [])
        self.assertEqual(list(operator.iterdir()), [receipt_path])

    def test_clean_snapshot_does_not_gain_optional_metadata(self):
        self.report('ready', b'STREAM ready: COMPLETE')
        self.write_launches([self.launch('ready', 1)])
        for bounded in (True, False):
            with self.subTest(bounded=bounded):
                snap = self.snapshot(bounded=bounded)
                self.assertNotIn('skipped', snap)
                self.assertEqual(len(snap['reports']), 1)
                self.assertEqual(len(snap['launches']), 1)

    def test_historical_unit_conflicting_with_operative_launch_or_running_row_refuses(self):
        current = self.launch('ready', 1)
        historical = self.launch('different-stream', 1, historical=True)
        running = dict(unit=current['unit'], seat=current['seat'], dir=current['dir'],
                       reading_at_launch=current['pool_at_launch'])
        for peer in ('launch', 'running'):
            rows = [current, historical] if peer == 'launch' else [historical]
            state = dict(last_reading=42.0, attributed=2.0,
                         running=[running] if peer == 'running' else [])
            self.state.write_text(json.dumps(state) + '\n')
            self.write_launches(rows)
            for bounded in (True, False):
                with self.subTest(peer=peer, bounded=bounded):
                    self.assertEqual(self.collect(bounded=bounded), {'unavailable': True})

    def test_matching_historical_unit_is_skipped_without_hiding_operative_launch(self):
        current = self.launch('ready', 1)
        historical = self.launch('ready', 1, historical=True)
        running = dict(unit=current['unit'], seat=current['seat'], dir=current['dir'],
                       reading_at_launch=current['pool_at_launch'])
        self.state.write_text(json.dumps(dict(last_reading=42.0, attributed=2.0,
                                              running=[running])) + '\n')
        self.write_launches([historical, current])
        for bounded in (True, False):
            with self.subTest(bounded=bounded):
                snap = self.snapshot(bounded=bounded)
                self.assertEqual(snap['launches'], [current])
                self.assertEqual(snap['skipped'], {'launches': [1], 'reports': []})
                validated = lane._rows(snap, str(self.home), self.key)
                self.assertEqual(list(validated['launches']), [current['unit']])
                self.assertEqual(list(validated['running']), [current['unit']])

    def _expected_skips(self, all_lines, dir_lines, reports=()):
        return {'reports': list(reports), 'launches': all_lines,
                'launches_invalid_dir': dir_lines}

    def _assert_launch_projection(self, snap, current):
        self.assertEqual(snap['launches'], current)
        validated = lane._rows(snap, str(self.home), self.key)
        self.assertEqual(set(validated['launches']), {r['unit'] for r in current})
        self.assertNotIn('skipped', validated)

    def _with_dir(self, number, path, *, historical=False):
        return dict(self.launch('template', number, historical=historical), dir=str(path))

    def test_outside_home_pre_sandbox_skips_with_dir_reason(self):
        current = self.launch('ready', 1)
        self.write_launches([self._with_dir(2, self.root / 'outside', historical=True),
                             current])
        snap = self.snapshot()
        self._assert_launch_projection(snap, [current])
        self.assertEqual(snap['skipped'], self._expected_skips([1], [1]))

    def test_outside_home_operative_skips_with_dir_reason(self):
        current = self.launch('ready', 1)
        self.write_launches([current, b'', self._with_dir(2, self.root / 'outside')])
        snap = self.snapshot()
        self._assert_launch_projection(snap, [current])
        self.assertEqual(snap['skipped'], self._expected_skips([3], [3]))

    def test_nested_worker_dirs_in_both_variants_skip_without_hiding_stream_root(self):
        self.report('workstream', b'STREAM workstream: COMPLETE')
        root = self.home / 'workstream'
        current = self.launch('workstream', 5)
        self.write_launches([
            self._with_dir(1, root / 'worker-work', historical=True),
            self._with_dir(2, root / 'worker-work'),
            self._with_dir(3, root / 'rebase-work' / 'tree', historical=True),
            self._with_dir(4, root / 'rebase-work' / 'tree'),
            current,
        ])
        snap = self.snapshot()
        self._assert_launch_projection(snap, [current])
        self.assertEqual(snap['skipped'], self._expected_skips([1, 2, 3, 4], [1, 2, 3, 4]))
        self.assertEqual(len(snap['reports']), 1)

    def test_dir_disqualifier_never_masks_another_bad_field(self):
        current = self.launch('ready', 1)
        invalid = self._with_dir(2, self.home / 'valid-stream' / 'worker-work')
        invalid_legacy = self._with_dir(3, self.root / 'outside', historical=True)
        defects = {
            'missing non-sandbox': {k: v for k, v in invalid_legacy.items() if k != 'ts'},
            'missing dir': {k: v for k, v in invalid.items() if k != 'dir'},
            'seat wrong type': dict(invalid, seat='2'),
            'non-string dir': dict(invalid, dir=8),
            'present unsupported sandbox': dict(invalid, sandbox='none'),
            'present null sandbox': dict(invalid, sandbox=None),
            'model wrong type': dict(invalid, model=['gpt-6.1-sol']),
            'malformed model': dict(invalid_legacy, model='bad / name'),
            'invalid chief': dict(invalid_legacy, chief='other'),
            'invalid unit': dict(invalid, unit='incorrect'),
            'ts wrong type': dict(invalid_legacy, ts='102.0'),
            'pool wrong type': dict(invalid, pool_at_launch=True),
            'duplicate key': b'{"seat":2,' + json.dumps(invalid).encode()[1:],
            'garbled JSON': json.dumps(invalid).encode()[:-1],
            'undecodable JSON': json.dumps(invalid).encode().replace(b'gpt-', b'\xff'),
            'non-object': [invalid],
        }
        for name, row in defects.items():
            self.write_launches([current, row])
            for bounded in (True, False):
                with self.subTest(name=name, bounded=bounded):
                    self.assertEqual(self.collect(bounded=bounded), {'unavailable': True})

    def test_dir_disqualified_rows_still_bind_launch_and_running_identities(self):
        invalid = self._with_dir(2, self.home / 'ready' / 'worker-work')
        current = self.launch('ready', 2)
        conflicts = {
            'operative root versus nested': [invalid, current],
            'historical versus operative dir': [
                self._with_dir(2, self.root / 'outside', historical=True), invalid],
            'same path different sandbox': [invalid, dict(invalid, sandbox='read-only')],
            'same path different model': [invalid, dict(invalid, model='gpt-6.1-terra')],
        }
        for name, rows in conflicts.items():
            for order in (rows, rows[::-1]):
                self.write_launches(order)
                for bounded in (True, False):
                    with self.subTest(name=name, order=order, bounded=bounded):
                        self.assertEqual(self.collect(bounded=bounded), {'unavailable': True})
        self.write_launches([invalid])
        self.state.write_text(json.dumps(dict(last_reading=42.0, attributed=2.0, running=[
            dict(unit=current['unit'], seat=current['seat'], dir=current['dir'],
                 reading_at_launch=current['pool_at_launch'])])) + '\n')
        for bounded in (True, False):
            self.assertEqual(self.collect(bounded=bounded), {'unavailable': True})

        # A matching nested running row is not excused by skipping its launch.
        self.state.write_text(json.dumps(dict(last_reading=42.0, attributed=2.0, running=[
            dict(unit=invalid['unit'], seat=invalid['seat'], dir=invalid['dir'],
                 reading_at_launch=invalid['pool_at_launch'])])) + '\n')
        for bounded in (True, False):
            self.assertEqual(self.collect(bounded=bounded), {'unavailable': True})

    def test_only_dir_disqualified_launches_collect_as_empty(self):
        self.write_launches([
            self._with_dir(1, self.root / 'outside', historical=True),
            b'',
            self._with_dir(2, self.home / 'old' / 'worker-work'),
        ])
        for bounded in (True, False):
            with self.subTest(bounded=bounded):
                snap = self.snapshot(bounded=bounded)
                self._assert_launch_projection(snap, [])
                self.assertEqual(snap['reports'], [])
                self.assertEqual(snap['skipped'], self._expected_skips([1, 3], [1, 3]))

    def _mixed_dir_fixture(self):
        good, current, old = self.mixed()
        with self.launches.open('ab') as stream:
            for row in [self._with_dir(6, self.home / 'nested-only' / 'worker-work'),
                        self._with_dir(7, self.root / 'outside', historical=True)]:
                stream.write(json.dumps(row).encode() + b'\n')
        return good, current, self._expected_skips([1, 4, 6, 7], [6, 7], old['reports'])

    def test_legacy_reader_parity_in_mixed_dir_fixture(self):
        good, current, skipped = self._mixed_dir_fixture()
        bounded = self.snapshot()
        legacy = self.snapshot(bounded=False)
        self.assertEqual(legacy, bounded)
        self._assert_launch_projection(legacy, current)
        self.assertEqual({r['path']: r['status'] for r in legacy['reports']}, good)
        self.assertEqual(legacy['skipped'], skipped)

    def test_two_pass_mixed_dir_snapshot_has_same_whole_file_marks(self):
        self._mixed_dir_fixture()
        first = self.snapshot()
        second = self.snapshot()
        self.assertEqual(first, second)
        for name, path in (('state_mark', self.state), ('launches_mark', self.launches)):
            raw = path.read_bytes()
            self.assertEqual(first[name], [path.stat().st_mtime_ns, len(raw),
                                           hashlib.sha256(raw).hexdigest()])

    def test_preview_counts_and_names_diverted_launches_without_projection_or_ring(self):
        _, _, skipped = self._mixed_dir_fixture()
        queue = self.root / 'dir-queue'
        queue.mkdir()
        operator = self.root / 'dir-operator'
        operator.mkdir(mode=0o700)
        receipt_path = operator / 'receipts.json'
        receipt_bytes = b'{"schema":1,"receipts":[]}'
        receipt_path.write_bytes(receipt_bytes)
        receipt_path.chmod(0o600)
        profile = {'ingest': 'shadow', 'offer': 'disabled', 'homes': (self.pair,),
                   'policy': hashlib.sha256(receipt_bytes).hexdigest()}
        packages, errors = [], {}

        def read_only(request):
            self.assertEqual(request['op'], 'chief-stream-read')
            return lane.bounded_lane_operation(request)

        with patch.object(conveyor, 'ROOT', queue), \
                patch.object(conveyor, 'CHIEF_OPERATOR_ROOT', operator):
            diag, = conveyor.run_chief_rollout(packages, errors, profile=profile,
                                                transport=read_only, now=100)
        self.assertEqual(diag['skipped'], skipped)
        self.assertEqual(diag['skipped_counts'], {'reports': 2, 'launches': 4})
        self.assertEqual(diag['skipped_launches_by_reason'], {'format': 2, 'invalid_dir': 2})
        self.assertEqual(diag['records'], {'chief-stream-seven-ready': 'built',
                                           'chief-stream-seven-paused': 'blocked'})
        self.assertEqual(diag['rings'], [])
        self.assertEqual(packages, [])
        self.assertEqual(errors, {})
        self.assertEqual(list(queue.iterdir()), [])
        self.assertEqual(list(operator.iterdir()), [receipt_path])
