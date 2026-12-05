"""Offline, synthetic fixtures for protected chief observation rollout."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import conveyor as c


CANARY = ('pc', 'seven')
EMPTY_LOG = hashlib.sha256(b'').hexdigest()
NOW = 100
NO_FIELDS = {'work_orders', 'work_order_pin', 'deliverable_manifest',
             'deliverable_manifest_sha256', 'seat_pool'}


def sample(machine, chief, status=None, *, stamp=10, slug='demo'):
    home, _ = c.chief_ingest.HOMES[machine, chief]
    reports = [] if status is None else [
        {'path': f'{home}/{slug}/CHIEF-REPORT.md',
         'status': status, 'mark': [stamp, 10, 'c' * 64]}]
    return {'state': {'last_reading': 42.0, 'attributed': 2.0, 'running': []},
            'state_mark': [1, 100, 'a' * 64], 'launches_mark': [2, 100, 'b' * 64],
            'launches': [], 'reports': reports}


def receipt(raw, pair=CANARY, sequence=1, predecessor=None):
    _, proofs = c._chief_observation(raw, *pair)
    (_, proof), = proofs
    return dict(proof, sequence=sequence, predecessor=predecessor,
                issued_at=NOW - 1, expires_at=NOW + 10)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def provision(root, receipts, *, mode='enabled', homes=(CANARY,)):
    payload = json.dumps({'schema': 1, 'receipts': receipts}, sort_keys=True).encode()
    policy = hashlib.sha256(payload).hexdigest()
    f = root / 'receipts.json'
    f.write_bytes(payload)
    f.chmod(0o600)
    for machine, chief in homes:
        if (machine, chief) not in c.chief_ingest.HOMES:
            continue
        anchor = root / f'anchor-{machine}-{chief}.json'
        if not anchor.exists():
            anchor.write_text(json.dumps({'generation': 0, 'digest': None}))
            anchor.chmod(0o600)
    return {'ingest': mode, 'offer': 'disabled', 'homes': homes, 'policy': policy}


class ChiefIngestEnablement(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.root, self.operator = self.scratch / 'queue', self.scratch / 'operator'
        self.root.mkdir()
        (self.root / 'packages').mkdir()
        self.operator.mkdir(mode=0o700)
        self.snapshots = {pair: sample(*pair) for pair in c.chief_ingest.HOMES}
        self.reads, self.rings = [], []
        self.identity = [1, 1, 0, EMPTY_LOG]
        self.lose_next_ack = False
        self.packages, self.errors = [], {}
        for field, value in [('ROOT', self.root), ('CHIEF_OPERATOR_ROOT', self.operator),
                             ('CHIEF_STREAM_INGEST_ENABLED', True)]:
            fixture = patch.object(c, field, value)
            fixture.start()
            self.addCleanup(fixture.stop)

    def transport(self, cfg):
        if cfg['op'] == 'chief-stream-read':
            pair = cfg['machine'], cfg['chief']
            self.reads.append(pair)
            snapshot = self.snapshots[pair]
            if isinstance(snapshot, Exception):
                raise snapshot
            return {'snapshot': copy.deepcopy(snapshot)}
        if cfg['op'] == 'chief-stream-ring':
            if cfg.get('phase') == 'identify':
                return {'identity': self.identity[:]}
            self.rings.append(copy.deepcopy(cfg))
            if self.lose_next_ack:
                self.lose_next_ack = False
                raise OSError('synthetic acknowledgement loss')
            return {'appended': True}
        self.fail('unexpected operation in isolated ingest: ' + str(cfg['op']))

    def run_pass(self, profile, *, now=NOW, monotonic=None):
        self.errors.clear()
        return c.run_chief_rollout(self.packages, self.errors, profile=profile,
                                   transport=self.transport, now=now, monotonic=monotonic)

    def seed_and_change(self, *, stamp=20):
        first = receipt(sample(*CANARY, status='COMPLETE'))
        self.snapshots[CANARY] = sample(*CANARY, status='COMPLETE')
        initial = provision(self.operator, [first])
        self.run_pass(initial)
        self.assertEqual(len(self.packages), 1)
        self.assertEqual(self.rings, [])
        raw = self.snapshots[CANARY] = sample(*CANARY, status='COMPLETE', stamp=stamp)
        changed = receipt(raw, sequence=2, predecessor=digest(first))
        return first, changed

    def queue_bytes(self):
        return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*')
                if p.is_file()}

    def assert_no_effect(self, before):
        self.assertEqual(self.queue_bytes(), before)
        self.assertEqual(self.packages, [])
        self.assertEqual(self.rings, [])

    def test_off_invalid_and_empty_profiles_never_read(self):
        before = self.queue_bytes()
        base = provision(self.operator, [])
        for profile in (None, dict(base, ingest='wrong'), dict(base, homes=()),
                        dict(base, homes=(CANARY, ('pc', 'unknown')))):
            with self.subTest(profile=profile):
                self.run_pass(profile)
                self.assertEqual(self.reads, [])
                self.assert_no_effect(before)

    def test_enabled_canary_has_exact_stable_observe_only_record_no_backlog_ring(self):
        raw = self.snapshots[CANARY] = sample(*CANARY, status='COMPLETE')
        profile = provision(self.operator, [receipt(raw)])
        self.run_pass(profile)
        self.assertEqual(self.reads, [CANARY])
        self.assertEqual(self.errors, {})
        record, = self.packages
        self.assertEqual((record['package_id'], record['machine'], record['chief'],
                          record['state']), ('chief-stream-seven-demo', 'pc', 'seven', 'built'))
        self.assertTrue(record['awaiting_five'])
        self.assertFalse(NO_FIELDS.intersection(record))
        self.assertEqual(self.rings, [])

    def test_receipt_with_seven_day_validity_qualifies(self):
        raw = self.snapshots[CANARY] = sample(*CANARY, status='COMPLETE')
        approved = receipt(raw)
        approved['expires_at'] = approved['issued_at'] + 604800
        self.run_pass(provision(self.operator, [approved]))
        self.assertEqual(self.errors, {})
        record, = self.packages
        self.assertEqual(record['state'], 'built')

    def test_receipt_with_validity_one_second_over_seven_days_is_refused(self):
        raw = self.snapshots[CANARY] = sample(*CANARY, status='COMPLETE')
        approved = receipt(raw)
        approved['expires_at'] = approved['issued_at'] + 604801
        before = self.queue_bytes()
        self.run_pass(provision(self.operator, [approved]))
        self.assertEqual(self.errors, {
            'chief-pc-seven': 'chief observation receipt unavailable or unqualified',
        })
        self.assert_no_effect(before)

    def test_all_home_read_fixture_never_falls_through_or_adds_a_ninth(self):
        homes = tuple(home for home in c.chief_ingest.HOMES if home != c.chief_ingest.AGY_HOME)
        self.run_pass(provision(self.operator, [], mode='shadow', homes=homes))
        self.assertEqual(len(homes), 8)
        self.assertCountEqual(self.reads, homes)
        self.assertEqual(self.rings, [])
        self.assertEqual(self.packages, [])

    def test_established_failed_home_is_isolated_within_selected_scope(self):
        other = next(pair for pair in c.chief_ingest.HOMES if pair[1] != CANARY[1])
        self.snapshots[CANARY] = OSError('synthetic stalled home')
        self.snapshots[other] = sample(*other, status='PARTIAL')
        profile = provision(self.operator, [receipt(self.snapshots[other], other)],
                            homes=(CANARY, other))
        self.run_pass(profile)
        self.assertCountEqual(self.reads, (CANARY, other))
        self.assertTrue(self.errors)
        record, = self.packages
        self.assertEqual((record['machine'], record['chief'], record['state']), (*other, 'built'))
        self.assertEqual(self.rings, [])

    def test_missing_or_unqualified_receipt_never_advances_operative_authority(self):
        raw = self.snapshots[CANARY] = sample(*CANARY, status='COMPLETE')
        genuine = receipt(raw)
        home = genuine['home']
        mismatches = {
            'machine': 'invalid', 'chief': 'eight', 'home': home + '/elsewhere',
            'stream': 'different', 'package_id': 'chief-stream-seven-different',
            'state_mark': [3, 100, 'e' * 64], 'launches_mark': [3, 100, 'e' * 64],
            'projection_digest': 'e' * 64, 'sequence': 2, 'predecessor': 'e' * 64,
            'expires_at': NOW - 1, 'report': None,
        }
        cases = [('omitted', [])] + [(name, [dict(genuine, **{name: value})])
                                     for name, value in mismatches.items()]
        before = self.queue_bytes()
        for name, receipts in cases:
            with self.subTest(name=name):
                self.run_pass(provision(self.operator, receipts))
                self.assert_no_effect(before)

    def test_receipt_file_changed_after_policy_pin_is_not_authority(self):
        raw = self.snapshots[CANARY] = sample(*CANARY, status='COMPLETE')
        profile = provision(self.operator, [receipt(raw)])
        protected_file = self.operator / 'receipts.json'
        protected_file.write_bytes(protected_file.read_bytes() + b'\n')
        before = self.queue_bytes()
        self.run_pass(profile)
        self.assert_no_effect(before)

    def test_shadow_with_qualified_report_never_applies_or_delivers(self):
        raw = self.snapshots[CANARY] = sample(*CANARY, status='BLOCKED')
        profile = provision(self.operator, [receipt(raw)], mode='shadow')
        before = self.queue_bytes()
        preview = self.run_pass(profile)
        self.assertEqual(self.reads, [CANARY])
        self.assert_no_effect(before)
        row, = preview
        self.assertEqual(row['records'], {'chief-stream-seven-demo': 'blocked'})
        self.assertEqual(row['rings'], [])  # Virgin snapshot predicts no historical rings.
        self.assertEqual(row['unqualified'], 0)

    def test_invalid_and_conflicting_source_rows_never_advance_home(self):
        raw = sample(*CANARY, status='COMPLETE')
        profile = provision(self.operator, [receipt(raw)])
        before = self.queue_bytes()

        def invalid_launch_rows():
            home, key = c.chief_ingest.HOMES[CANARY]
            first = dict(chief=key, unit=f'chief-{key}-s2-20261116-001253',
                         seat=2, ts=123.0, model='gpt-6.2-sol',
                         pool_at_launch=42.0, dir=f'{home}/demo', sandbox='read-only')
            return [first, dict(first, dir=f'{home}/other')]

        bad_sources = (
            dict(raw, state=dict(raw['state'], running=None)),
            dict(raw, launches=invalid_launch_rows()),
            dict(raw, reports=raw['reports'] * 2),
            dict(raw, state_mark=[1, 100, 'bad']),
        )
        for bad in bad_sources:
            with self.subTest(bad=bad):
                self.snapshots[CANARY] = bad
                self.run_pass(profile)
                self.assertTrue(self.errors)
                self.assert_no_effect(before)

    def test_cross_host_same_chief_slug_does_not_merge_records(self):
        other = next(pair for pair in c.chief_ingest.HOMES
                     if pair[1] == CANARY[1] and pair != CANARY)
        pc = self.snapshots[CANARY] = sample(*CANARY, status='COMPLETE')
        handheld = self.snapshots[other] = sample(*other, status='BLOCKED')
        profile = provision(self.operator, [receipt(pc), receipt(handheld, other)],
                            homes=(CANARY, other))
        self.run_pass(profile)
        self.assertCountEqual(self.reads, (CANARY, other))
        self.assertTrue(self.errors)
        record, = self.packages
        self.assertEqual(record['package_id'], 'chief-stream-seven-demo')
        self.assertEqual(record['work_dir'], c.chief_ingest.HOMES[record['machine'], 'seven'][0] + '/demo')
        self.assertEqual(record['state'], {'pc': 'built', other[0]: 'blocked'}[record['machine']])
        self.assertEqual(self.rings, [])
        self.assertFalse(NO_FIELDS.intersection(record))

    def test_changed_mark_with_same_content_requires_new_receipt_and_previews_ring(self):
        first, changed = self.seed_and_change()
        before = self.queue_bytes()
        self.assertEqual(first['report'], changed['report'])
        self.assertNotEqual(first['projection_digest'], changed['projection_digest'])
        self.run_pass(provision(self.operator, [first]))
        self.assertEqual(self.queue_bytes(), before)
        self.assertEqual(self.rings, [])
        predicted, = self.run_pass(provision(self.operator, [changed], mode='shadow'))
        self.assertEqual(predicted['records'], {'chief-stream-seven-demo': 'built'})
        self.assertEqual(len(predicted['rings']), 1)
        self.assertEqual(self.queue_bytes(), before)
        self.assertEqual(self.rings, [])
        self.run_pass(provision(self.operator, [changed]))
        p, = self.packages
        self.assertEqual(p['state'], 'built')
        self.assertEqual(len(self.rings), 1)
        after = self.queue_bytes()
        self.run_pass(provision(self.operator, [changed]))
        self.assertEqual(len(self.rings), 1)
        self.assertEqual(self.queue_bytes(), after)
        self.snapshots[CANARY] = sample(*CANARY, status='COMPLETE')
        self.run_pass(provision(self.operator, [first]))
        self.assertEqual(len(self.rings), 1)
        self.assertEqual(self.queue_bytes(), after)

    def test_missing_corrupt_and_stale_checkpoint_cannot_reinitialize(self):
        first, _ = self.seed_and_change()
        checkpoint = self.root / 'chief-checkpoint-pc-seven.json'
        anchor = self.operator / 'anchor-pc-seven.json'
        good = checkpoint.read_bytes()
        last_anchor = anchor.read_bytes()
        original = copy.deepcopy(self.packages)
        profile = provision(self.operator, [first])
        for scenario in ('missing', 'corrupt', 'stale'):
            with self.subTest(scenario=scenario):
                if scenario == 'missing':
                    checkpoint.unlink()
                elif scenario == 'corrupt':
                    checkpoint.write_text('{')
                else:
                    checkpoint.write_bytes(good)
                self.run_pass(profile, now=NOW + (100000 if scenario == 'stale' else 0))
                self.assertTrue(self.errors)
                self.assertEqual(self.packages, original)
                self.assertEqual(anchor.read_bytes(), last_anchor)
                self.assertEqual(self.rings, [])
                checkpoint.write_bytes(good)

    def test_ambiguous_append_retries_exactly_once_after_pause_with_same_wire_identity(self):
        _, second = self.seed_and_change()
        approved = provision(self.operator, [second])
        self.lose_next_ack = True
        self.run_pass(approved)
        first_wire, = self.rings
        pid = 'chief-stream-seven-demo'
        saved = self.root / 'packages' / f'{pid}.json'
        initial_record = json.loads(saved.read_text())
        self.assertEqual(sum(e['event'] == 'chief-stream-finished' for e in initial_record['events']), 2)
        before = self.queue_bytes()
        self.run_pass(None)
        self.assertEqual(self.rings, [first_wire])
        self.assertEqual(self.queue_bytes(), before)
        self.packages = [json.loads(saved.read_text())]  # Cold controller, durable record/outbox only.
        self.run_pass(approved)
        self.assertEqual(self.rings, [first_wire, first_wire])
        self.assertEqual(json.loads(saved.read_text()), initial_record)
        self.run_pass(approved)
        self.assertEqual(len(self.rings), 2)
        self.assertEqual(json.loads(saved.read_text()), initial_record)

    def test_overlarge_snapshot_is_atomic_and_does_not_create_an_observation(self):
        raw = self.snapshots[CANARY] = sample(*CANARY, status='COMPLETE')
        profile = provision(self.operator, [receipt(raw)])
        raw['reports'][0]['unused'] = 'x' * (2 * 1024 * 1024)
        before = self.queue_bytes()
        self.run_pass(profile)
        self.assertEqual(self.reads, [CANARY])
        self.assertTrue(self.errors)
        self.assert_no_effect(before)

    def test_interrupted_checkpoint_publish_recovers_event_and_pending_ring_once(self):
        _, second = self.seed_and_change()
        approved = provision(self.operator, [second])
        saved = self.root / 'packages' / 'chief-stream-seven-demo.json'
        checkpoint = self.root / 'chief-checkpoint-pc-seven.json'
        old_checkpoint = checkpoint.read_bytes()
        original_write = c._chief_write

        def fail_checkpoint(path, value):
            if path == checkpoint:
                raise OSError('synthetic power loss after writing record')
            original_write(path, value)

        with patch.object(c, '_chief_write', side_effect=fail_checkpoint):
            self.run_pass(approved)
        durable = json.loads(saved.read_text())
        candidate = durable['events'][-1]['evidence']['chief_ring']
        self.assertEqual(checkpoint.read_bytes(), old_checkpoint)
        self.assertEqual(self.rings, [])
        self.assertTrue((self.operator / 'pending-pc-seven.json').is_file())
        self.packages = [durable]
        self.run_pass(approved)
        self.assertFalse((self.operator / 'pending-pc-seven.json').exists())
        wire, = self.rings
        self.assertEqual({key: wire[key] for key in candidate}, candidate)
        self.assertEqual(json.loads(saved.read_text()), durable)
        self.run_pass(approved)
        self.assertEqual(self.rings, [wire])

    def test_deadline_overrun_refuses_first_home_and_does_not_begin_second(self):
        other = next(pair for pair in c.chief_ingest.HOMES if pair[1] != CANARY[1])
        profile = provision(self.operator, [], homes=(CANARY, other))
        stamps = iter([0, 0, 0, 10, 10])
        before = self.queue_bytes()
        self.run_pass(profile, monotonic=lambda: next(stamps, 10))
        self.assertEqual(self.reads, [CANARY])
        self.assertTrue(self.errors)
        self.assert_no_effect(before)

    def test_continuation_never_publishes_incomplete_or_mixed_snapshot(self):
        import base64
        raw = json.dumps({'payload': 'a' * 70000}, sort_keys=True).encode()
        digest = hashlib.sha256(raw).hexdigest()
        responses = []
        now = [0]
        profile = {'ingest': 'shadow', 'policy': 'd' * 64}
        def transport(cfg):
            page = cfg['page']
            responses.append(page)
            block = raw[page * c._CHIEF_PAGE_SIZE:(page + 1) * c._CHIEF_PAGE_SIZE]
            if page == 0:
                now[0] = 2
            return {'page': page, 'total': len(raw), 'sha256': digest,
                    'data': base64.b64encode(block).decode()}
        def clock():
            value = now[0]
            if value == 2:
                now[0] = 4
            return value
        try:
            self.assertIsNone(c._chief_collect(profile, *CANARY, transport, 3, clock))
            self.assertEqual(responses, [0])
            self.assertFalse(self.queue_bytes())
            now[0] = 0
            actual = c._chief_collect(profile, *CANARY, transport, 3, lambda: now[0])
            self.assertEqual(actual, json.loads(raw))
            self.assertEqual(responses, [0, 1])
        finally:
            c._CHIEF_COLLECTION.clear()

    def test_queue_claim_cannot_mint_protected_ring_authority(self):
        first = receipt(sample(*CANARY, status='COMPLETE'))
        self.snapshots[CANARY] = sample(*CANARY, status='COMPLETE')
        profile = provision(self.operator, [first])
        self.run_pass(profile)
        rec, = self.packages
        ev = copy.deepcopy(rec['events'][-1])
        ev['event_id'] += ':unapproved-fixture'
        ev['evidence']['chief_ring'] = {
            'op': 'chief-stream-ring', 'machine': CANARY[0], 'chief': CANARY[1],
            'stream': 'demo', 'path': rec['chief_report'], 'epoch_ms': NOW * 1000}
        ev['evidence']['chief_ring_log'] = self.identity[:]
        rec['events'].append(ev)
        self.run_pass(profile)
        self.assertEqual(self.rings, [])
        self.assertIn('ring-' + ev['event_id'], self.errors)

    def test_bounded_lane_never_redirects_pending_ring_after_watcher_rotation(self):
        home = self.scratch / 'fake-chief'
        home.mkdir()
        log = self.scratch / 'fake-watcher.log'
        log.write_text('existing line\n')
        path = str(home / 'demo' / 'CHIEF-REPORT.md')
        request = dict(op='chief-stream-ring', machine=CANARY[0], chief=CANARY[1],
                       stream='demo', path=path, epoch_ms=100000, bounded=True)
        lane = c.chief_ingest
        with patch.dict(lane.HOMES, {CANARY: (str(home), 'pc')}), \
                patch.dict(lane.RING_LOG, {CANARY[0]: str(log)}):
            identified = lane.lane_operation(dict(request, phase='identify'))
            append = dict(request, phase='append', identity=identified['identity'])
            self.assertEqual(lane.lane_operation(append), {'appended': True})
            self.assertEqual(lane.lane_operation(append), {'appended': True})
            self.assertEqual(log.read_text(), 'existing line\n' + lane._line(CANARY[0], path, 100000))
            old = log.with_suffix('.old')
            log.rename(old)
            log.write_text('new watcher generation\n')
            self.assertEqual(lane.lane_operation(append), {'unavailable': True})
            self.assertEqual(log.read_text(), 'new watcher generation\n')
            self.assertEqual(old.read_text().count(lane._line(CANARY[0], path, 100000)), 1)
