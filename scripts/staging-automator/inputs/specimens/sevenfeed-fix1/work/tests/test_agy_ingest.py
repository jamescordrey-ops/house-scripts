"""Offline agy source, projection and profile checks."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import conveyor as c
from tests.test_chief_ingest_enablement import NOW, provision, receipt, sample


AGY = c.chief_ingest.AGY_HOME
LEGACY = ('pc', 'seven')
STAMP = '20261117-213817-4039868'


class AgyIngestTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / 'queue'
        self.operator = Path(scratch.name) / 'operator'
        self.home = Path(scratch.name) / 'agy-jobs'
        for folder in (self.root, self.root / 'packages', self.operator, self.home):
            folder.mkdir(mode=0o700)
        self.job = self.home / STAMP
        self.job.mkdir()
        self.status = self.job / 'status.txt'
        self.status.write_text(
            f'STATUS OK job={self.job} model=account-default effort=medium secs=1 rc=0 session=agy\n')
        (self.job / 'result.txt').write_text('fixture result\n')
        self.log = Path(scratch.name) / 'ring.log'
        self.log.write_text(c.chief_ingest._line('pc', str(self.status), 1000))
        self.calls = []
        for fixture in (patch.object(c, 'ROOT', self.root),
                        patch.object(c, 'CHIEF_OPERATOR_ROOT', self.operator),
                        patch.dict(c.chief_ingest.HOMES, {AGY: (str(self.home), AGY[1])}),
                        patch.dict(c.chief_ingest.RING_LOG, {'pc': str(self.log)})):
            fixture.start()
            self.addCleanup(fixture.stop)

    def read(self):
        return c.chief_ingest.lane_operation(
            {'op': 'chief-stream-read', 'machine': AGY[0], 'chief': AGY[1], 'bounded': True})

    def transport(self, request):
        self.calls.append(request)
        self.assertEqual(request['op'], 'chief-stream-read')
        if (request['machine'], request['chief']) == AGY:
            return c.chief_ingest.lane_operation(request)
        return {'snapshot': sample(*LEGACY, 'COMPLETE')}

    def project(self, snapshot):
        snap, proofs = c._chief_observation(snapshot, *AGY)
        records, _ = c._chief_project(*AGY, None, snap, [], NOW)
        return records, proofs

    def test_finished_maps_to_one_built_stream(self):
        records, proofs = self.project(self.read()['snapshot'])
        (row,) = records.values()
        self.assertEqual(row['package_id'], f'chief-stream-seven-gemini-{STAMP}')
        self.assertEqual((row['state'], row['work_dir'], row['chief_report']),
                         ('built', str(self.job), str(self.status)))
        self.assertEqual([name for name, _ in proofs], [STAMP])
        self.assertTrue(row['awaiting_five'])
        c.chief_ingest.validate_record(row)

    def test_unfinished_folder_even_with_ring_maps_to_none(self):
        self.status.unlink()
        self.assertEqual(self.project(self.read()['snapshot']), ({}, ()))

    def test_finish_waits_for_its_pc_ring(self):
        self.log.write_text(c.chief_ingest._line('handheld', str(self.status), 1000))
        self.assertEqual(self.project(self.read()['snapshot']), ({}, ()))

    def test_found_on_add_ring_in_rotated_log_is_a_finish(self):
        line = self.log.read_text().rstrip('\n')
        self.log.with_suffix('.log.1').write_text(line + ' (found on add)\n')
        self.log.write_text('')
        records, _ = self.project(self.read()['snapshot'])
        self.assertEqual(len(records), 1)

    def test_colliding_second_home_refuses_and_keeps_first_record(self):
        slug = 'gemini-' + STAMP
        raw = sample(*LEGACY, 'COMPLETE', slug=slug)
        first, _ = c._chief_observation(raw, *LEGACY)
        records, _ = c._chief_project(*LEGACY, None, first, [], NOW)
        packages = list(records.values())
        before = copy.deepcopy(packages)
        errors = {}
        profile = provision(self.operator, [receipt(self.read()['snapshot'], AGY)],
                            mode='shadow', homes=(AGY,))
        self.assertEqual(c.run_chief_rollout(packages, errors, profile=profile,
                                            transport=self.transport, now=NOW), [])
        self.assertEqual(set(errors), {'chief-pc-seven-gemini'})
        self.assertEqual(packages, before)
        self.assertEqual(list((self.root / 'packages').iterdir()), [])

    def test_shipped_shadow_projects_no_records_or_offers_durably(self):
        raw = self.read()['snapshot']
        provisioned = provision(self.operator, [receipt(raw, AGY)], homes=(AGY,))
        profile = dict(c.CHIEF_ROLLOUT_PROFILE, homes=(AGY,), policy=provisioned['policy'],
                       home_overrides={AGY: {'ingest': 'shadow'}})
        errors, packages = {}, []
        before = {p: p.read_bytes() for p in self.operator.iterdir()}
        (preview,) = c.run_chief_rollout(packages, errors, profile=profile,
                                        transport=self.transport, now=NOW)
        self.assertEqual(preview['records'], {f'chief-stream-seven-gemini-{STAMP}': 'built'})
        self.assertEqual((preview['rings'], preview['unqualified'], packages, errors), ([], 0, [], {}))
        self.assertEqual([r['op'] for r in self.calls], ['chief-stream-read'])
        self.assertEqual(list((self.root / 'packages').iterdir()), [])
        self.assertEqual({p: p.read_bytes() for p in self.operator.iterdir()}, before)

        self.calls.clear()
        diagnostics = []
        c.chief_pre_drive({'package_id': 'fixture', 'machine': 'pc'}, mode=profile['offer'],
                          admission=self.fail, transport=self.transport, emit=self.fail,
                          park=self.fail, now=NOW, allowed_homes=(AGY,), diagnostics=diagnostics)
        self.assertEqual([row['decision'] for row in diagnostics], ['no-approved-home'])
        self.assertEqual(self.calls, [])

    def test_malformed_carrier_fails_only_agy_home(self):
        (self.job / 'usage.txt').write_bytes(b'\xff')
        self.assertEqual(self.read(), {'unavailable': True})
        legacy = receipt(sample(*LEGACY, 'COMPLETE'), LEGACY)
        profile = provision(self.operator, [legacy], homes=(AGY, LEGACY))
        profile.update(generation=7, home_overrides={AGY: {'ingest': 'shadow'},
                                                     LEGACY: {'generation': 6}})
        errors, packages = {}, []
        c.run_chief_rollout(packages, errors, profile=profile, transport=self.transport, now=NOW)
        self.assertEqual(set(errors), {'chief-pc-seven-gemini'})
        self.assertEqual([p['package_id'] for p in packages], ['chief-stream-seven-demo'])
        saved = json.loads((self.root / 'chief-checkpoint-pc-seven.json').read_bytes())
        self.assertEqual(saved['policy_generation'], 6)
        self.assertFalse((self.root / 'chief-checkpoint-pc-seven-gemini.json').exists())

    def test_carrier_replaced_during_read_refuses_home(self):
        original = c.chief_ingest._bounded_source_at

        def replace_after_read(parent, name, budget):
            read = original(parent, name, budget)
            if name == 'result.txt':
                (self.job / name).write_text('replacement result\n')
            return read

        with patch.object(c.chief_ingest, '_bounded_source_at', side_effect=replace_after_read):
            self.assertEqual(self.read(), {'unavailable': True})

    def assert_shipped_shadow_previews_retained_finishes(self, count):
        expected = {c.chief_ingest._id(AGY[1], STAMP): 'built'}
        rings = [self.log.read_text()]
        for number in range(1, count):
            stamp = f'20261117-2100{number:02d}-{10000 + number}'
            job = self.home / stamp
            job.mkdir()
            (job / 'result.txt').write_text('fixture result\n')
            status = job / 'status.txt'
            status.write_text(
                f'STATUS OK job={job} model=account-default effort=medium secs=1 rc=0 session=agy\n')
            rings.append(c.chief_ingest._line('pc', str(status), 1000 + number))
            expected[c.chief_ingest._id(AGY[1], stamp)] = 'built'
        self.log.write_text(''.join(rings))

        shipped = c.CHIEF_ROLLOUT_PROFILE
        provisioned = provision(self.operator, [], homes=shipped['homes'])
        profile = dict(shipped, policy=provisioned['policy'])
        snapshots = {pair: sample(*pair) for pair in c.CHIEF_GEN6_HOMES}
        for pair, raw in snapshots.items():
            label = '-'.join(pair)
            checkpoint, anchor = c._chief_checkpoint_paths(self.operator, label)
            snapshot, _ = c._chief_observation(raw, *pair)
            saved = {'generation': 1, 'home': label, 'policy_generation': 6, 'at': NOW,
                     'snapshot': snapshot, 'receipts': {}, 'operative_reports': {},
                     'new_ring_authorities': {}}
            c._chief_write(checkpoint, saved)
            c._chief_write(anchor, {'generation': 1, 'digest': c._chief_sha(saved)})

        def transport(request):
            self.assertEqual(request['op'], 'chief-stream-read')
            pair = request['machine'], request['chief']
            if pair == AGY:
                return c.chief_ingest.lane_operation(request)
            return {'snapshot': snapshots[pair]}

        def state_files():
            return {p: p.read_bytes() for root in (self.root, self.operator)
                    for p in root.rglob('*') if p.is_file()}

        before = state_files()
        packages, errors = [], {}
        previews = c.run_chief_rollout(packages, errors, profile=profile,
                                       transport=transport, now=NOW)
        self.assertEqual(errors, {})
        (preview,) = previews
        self.assertEqual(preview['home'], '-'.join(AGY))
        self.assertEqual(len(preview['records']), count)
        self.assertEqual(preview['records'], expected)
        self.assertEqual(preview['rings'], [])
        self.assertEqual(packages, [])
        self.assertEqual(list((self.root / 'packages').iterdir()), [])
        self.assertEqual(state_files(), before)

    def test_shipped_shadow_previews_13_retained_finishes(self):
        self.assert_shipped_shadow_previews_retained_finishes(13)

    def test_shipped_shadow_previews_33_retained_finishes(self):
        self.assert_shipped_shadow_previews_retained_finishes(33)
