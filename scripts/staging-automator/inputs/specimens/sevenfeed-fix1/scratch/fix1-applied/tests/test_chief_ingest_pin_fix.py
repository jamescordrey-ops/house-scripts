"""Exercise the chief lane's path pins on an offline Bazzite-shaped tree."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from conveyor import chief_ingest as lane


class ChiefIngestPinFix(unittest.TestCase):
    machine, chief = 'pc', 'seven'
    key = 'pc'

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.direct_parent = self.root / 'var' / 'home'
        self.direct_parent.mkdir(parents=True)
        self.alias_parent = self.root / 'home'
        self.alias_parent.symlink_to(self.direct_parent, target_is_directory=True)
        self.direct_home = self.direct_parent / 'bazzite' / 'chief'
        self.alias_home = self.alias_parent / 'bazzite' / 'chief'
        self.relative_report = 'example/CHIEF-REPORT.md'
        self._make_home(self.direct_home)
        suffix = Path('bazzite/.local/state/doorbell/ring.log')
        self.direct_log = self.direct_parent / suffix
        self.alias_log = self.alias_parent / suffix
        self.direct_log.parent.mkdir(parents=True)
        self.direct_log.write_text('prior log entry\n')

    def _make_home(self, home):
        report = home / self.relative_report
        report.parent.mkdir(parents=True)
        report.write_text('STREAM example: COMPLETE\nSynthetic report body.\n')
        (home / f'state-{self.key}.json').write_text(json.dumps(
            {'last_reading': 42.0, 'attributed': 2.0, 'running': []}))
        (home / 'launches.jsonl').write_text('')

    def _read(self, home, *, bounded):
        request = {'op': 'chief-stream-read', 'machine': self.machine, 'chief': self.chief}
        operation = lane.lane_operation
        if bounded:
            request['bounded'] = True
            operation = lane.bounded_lane_operation
        with patch.dict(lane.HOMES, {(self.machine, self.chief): (str(home), self.key)}):
            return operation(request)

    def _ring(self, log, phase, **extra):
        request = dict(op='chief-stream-ring', machine=self.machine, chief=self.chief,
                       bounded=True, stream='example', path=str(self.alias_home / self.relative_report),
                       epoch_ms=1794888659384, phase=phase, **extra)
        with patch.dict(lane.HOMES,
                        {(self.machine, self.chief): (str(self.alias_home), self.key)}), \
                patch.dict(lane.RING_LOG, {self.machine: str(log)}):
            return lane.bounded_lane_operation(request)

    def _line(self):
        return lane._line(self.machine, str(self.alias_home / self.relative_report), 1794888659384)

    def test_bounded_alias_read_equals_direct_snapshot_except_for_pinned_spelling(self):
        direct = self._read(self.direct_home, bounded=True)['snapshot']
        reply = self._read(self.alias_home, bounded=True)
        self.assertIn('snapshot', reply)
        aliased = reply['snapshot']
        expected = copy.deepcopy(direct)
        (row,) = expected['reports']
        self.assertEqual(row['path'], str(self.direct_home / self.relative_report))
        row['path'] = str(self.alias_home / self.relative_report)
        self.assertEqual(aliased, expected)
        self.assertEqual(row['status'], 'COMPLETE')
        self.assertNotIn(str(self.direct_parent), json.dumps(aliased))

    def test_legacy_alias_read_retains_report_spelling(self):
        reply = self._read(self.alias_home, bounded=False)
        self.assertIn('snapshot', reply)
        legacy = reply['snapshot']
        self.assertEqual(legacy, self._read(self.alias_home, bounded=True)['snapshot'])
        (row,) = legacy['reports']
        self.assertEqual(row['path'], str(self.alias_home / self.relative_report))
        self.assertEqual(row['status'], 'COMPLETE')

    def test_bounded_ring_through_alias_identifies_and_appends_exactly_once(self):
        reply = self._ring(self.alias_log, 'identify')
        self.assertIn('identity', reply)
        identity = reply['identity']
        self.assertEqual(identity, self._ring(self.direct_log, 'identify')['identity'])
        for _ in range(2):
            self.assertEqual(self._ring(self.alias_log, 'append', identity=identity), {'appended': True})
        written = self.direct_log.read_text()
        self.assertEqual(written, 'prior log entry\n' + self._line())
        self.assertIn(str(self.alias_home / self.relative_report), written)
        self.assertNotIn(str(self.direct_parent), written)

    def test_legacy_append_through_alias_preserves_pinned_spelling(self):
        lane._append_once(str(self.alias_log), self._line())
        lane._append_once(str(self.alias_log), self._line())
        written = self.direct_log.read_text()
        self.assertEqual(written, 'prior log entry\n' + self._line())
        self.assertIn(str(self.alias_home / self.relative_report), written)
        self.assertNotIn(str(self.direct_parent), written)

    def test_different_existing_leaf_target_refused_before_both_source_reads(self):
        other = self.root / 'different-chief'
        self._make_home(other)  # An otherwise valid source, not the pinned directory.
        redirected = self.alias_home.with_name('redirected-chief')
        redirected.symlink_to(other, target_is_directory=True)
        with patch.object(lane, '_read') as legacy_open, \
                patch.object(lane, '_bounded_source_at') as bounded_open:
            self.assertEqual(self._read(redirected, bounded=True), {'unavailable': True})
            self.assertEqual(self._read(redirected, bounded=False), {'unavailable': True})
            legacy_open.assert_not_called()
            bounded_open.assert_not_called()

    def test_different_existing_leaf_target_refused_by_both_ring_writers(self):
        other = self.root / 'different.log'
        other.write_text('other log sentinel\n')
        redirected = self.alias_log.with_name('redirected.log')
        redirected.symlink_to(other)
        identity = self._ring(self.direct_log, 'identify')['identity']
        self.assertEqual(self._ring(redirected, 'identify'), {'unavailable': True})
        self.assertEqual(self._ring(redirected, 'append', identity=identity), {'unavailable': True})
        with self.assertRaises((OSError, ValueError)):
            lane._append_once(str(redirected), self._line())
        self.assertEqual(other.read_text(), 'other log sentinel\n')
        self.assertEqual(self.direct_log.read_text(), 'prior log entry\n')

    def test_missing_home_and_log_still_fail_closed_at_all_sites(self):
        missing_home = self.alias_home.with_name('missing-chief')
        missing_log = self.alias_log.with_name('missing.log')
        for bounded in (False, True):
            self.assertEqual(self._read(missing_home, bounded=bounded), {'unavailable': True})
        identity = self._ring(self.direct_log, 'identify')['identity']
        self.assertEqual(self._ring(missing_log, 'identify'), {'unavailable': True})
        self.assertEqual(self._ring(missing_log, 'append', identity=identity), {'unavailable': True})
        with self.assertRaises((OSError, ValueError)):
            lane._append_once(str(missing_log), self._line())
        self.assertFalse(missing_home.exists())
        self.assertFalse(missing_log.exists())
        self.assertEqual(self.direct_log.read_text(), 'prior log entry\n')

    def test_non_bazzite_parent_redirect_never_qualifies_as_pin(self):
        base = self.root / 'alternate'
        base.mkdir()
        replacement = self.root / 'unexpected-parent'
        replacement.mkdir()
        self._make_home(replacement / 'bazzite' / 'chief')
        other_log = replacement / 'bazzite' / 'ring.log'
        other_log.write_text('other watcher sentinel\n')
        (base / 'home').symlink_to(replacement, target_is_directory=True)
        other_home_alias = base / 'home' / 'bazzite' / 'chief'
        other_log_alias = base / 'home' / 'bazzite' / 'ring.log'
        with patch.object(lane, '_read') as legacy_open, \
                patch.object(lane, '_bounded_source_at') as bounded_open:
            self.assertEqual(self._read(other_home_alias, bounded=True), {'unavailable': True})
            self.assertEqual(self._read(other_home_alias, bounded=False), {'unavailable': True})
            legacy_open.assert_not_called()
            bounded_open.assert_not_called()
        identity = self._ring(self.direct_log, 'identify')['identity']
        self.assertEqual(self._ring(other_log_alias, 'identify'), {'unavailable': True})
        self.assertEqual(self._ring(other_log_alias, 'append', identity=identity), {'unavailable': True})
        with self.assertRaises((OSError, ValueError)):
            lane._append_once(str(other_log_alias), self._line())
        self.assertEqual(other_log.read_text(), 'other watcher sentinel\n')
