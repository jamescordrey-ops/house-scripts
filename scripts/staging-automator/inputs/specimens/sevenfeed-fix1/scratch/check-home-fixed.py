from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json

import importlib.util

ROOT = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location("baseline", ROOT / "inputs/conveyor/conveyor.py")
baseline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(baseline)
import conveyor as candidate
from tests.test_chief_ingest_enablement import NOW, provision, sample

old = baseline._chief_profile(baseline.CHIEF_ROLLOUT_PROFILE)
new = candidate._chief_profile(candidate.CHIEF_ROLLOUT_PROFILE)
agy = ('pc', 'seven-gemini')
assert new['homes'] == old['homes'] + (agy,)
assert candidate.chief_ingest.HOMES == {
    **baseline.chief_ingest.HOMES, agy: ('/home/bazzite/agy-jobs', 'seven-gemini')}
assert candidate.chief_ingest.RING_LOG == baseline.chief_ingest.RING_LOG
assert new['offer'] == old['offer'] == candidate.CHIEF_OFFER_MODE == 'shadow'
assert dict(new, **new['home_overrides'][agy])['ingest'] == 'shadow'
for home in old['homes']:
    override = new['home_overrides'][home]
    assert override == {'generation': old['generation']} == {'generation': 6}
    assert dict(new, **override)['ingest'] == old['ingest'] == 'enabled'
for _, chief in baseline.chief_ingest.HOMES:
    assert baseline.chief_ingest._id(chief, 'example') == candidate.chief_ingest._id(chief, 'example')
assert new['generation'] == 7 and 'generation' not in new['home_overrides'][agy]
print('PASS shipped profile, complete roster, legacy naming, ring routes, split generation and shadow')

gen6 = json.loads((ROOT / 'EVIDENCE-gen6-receipts.json').read_bytes())
gen7 = json.loads((ROOT / 'GEN7-RECEIPTS-MANIFEST.json').read_bytes())
assert gen7['schema'] == gen6['schema']
assert gen7['receipts'][:57] == gen6['receipts']
rows = gen7['receipts'][57:]
stamps = [line.split('\t')[0] for line in (ROOT / 'scratch/census-1.tsv').read_text().splitlines()]
assert [row['stream'] for row in rows] == stamps == sorted(stamps)
assert {row['package_id'] for row in gen6['receipts']}.isdisjoint(row['package_id'] for row in rows)
assert all((row['machine'], row['chief']) == agy
           and row['package_id'] == candidate.chief_ingest._id(agy[1], row['stream'])
           and (row['sequence'], row['predecessor'], row['issued_at'], row['expires_at'])
           == (1, None, 1794969539, 1795574339) for row in rows)
print('PASS existing 57 receipt rows and five new IDs/issuance fields')

def build_job(home, number, result='ok\n'):
    stamp = f'20261117-21{number // 60:02d}{number % 60:02d}-{10000 + number}'
    job = home / stamp
    job.mkdir()
    (job / 'result.txt').write_text(result)
    status = job / 'status.txt'
    status.write_text(f'STATUS OK job={job} model=account-default effort=medium secs=1 rc=0 session=agy\n')
    return candidate.chief_ingest._line('pc', str(status), 1000 + number)

with TemporaryDirectory() as temp:
    root = Path(temp)
    home, operator, queue = (root / name for name in ('agy-jobs', 'operator', 'queue'))
    for directory in (home, operator, queue, queue / 'packages'):
        directory.mkdir(mode=0o700)
    log = root / 'ring.log'
    rings = []
    legacy_homes = old['homes']
    legacy_samples = {pair: sample(*pair) for pair in legacy_homes}
    manifest = operator / 'receipts.json'
    manifest.write_bytes((ROOT / 'GEN7-RECEIPTS-MANIFEST.json').read_bytes())
    manifest.chmod(0o600)
    profile = new
    with patch.object(candidate, 'ROOT', queue), patch.object(candidate, 'CHIEF_OPERATOR_ROOT', operator), \
            patch.dict(candidate.chief_ingest.HOMES, {agy: (str(home), agy[1])}), \
            patch.dict(candidate.chief_ingest.RING_LOG, {'pc': str(log)}):
        for pair in legacy_homes:
            label = '-'.join(pair)
            checkpoint, anchor = candidate._chief_checkpoint_paths(operator, label)
            snapshot, proofs = candidate._chief_observation(legacy_samples[pair], *pair)
            assert not proofs
            body = {'generation': 1, 'home': label, 'policy_generation': 6, 'at': NOW,
                    'snapshot': snapshot, 'receipts': {}, 'operative_reports': {}, 'new_ring_authorities': {}}
            candidate._chief_write(checkpoint, body)
            candidate._chief_write(anchor, {'generation': 1, 'digest': candidate._chief_sha(body)})

        agy_pages = []

        def transport(request):
            pair = request['machine'], request['chief']
            if pair == agy:
                agy_pages.append(request['page'])
                return candidate.chief_ingest.lane_operation(request)
            return {'snapshot': legacy_samples[pair]}

        for count in range(1, 201):
            rings.append(build_job(home, count))
            if count not in (5, 12, 13, 32, 33, 200):
                continue
            log.write_text(''.join(rings))
            raw = candidate.chief_ingest.lane_operation(
                {'op': 'chief-stream-read', 'machine': 'pc', 'chief': agy[1], 'bounded': True})['snapshot']
            assert len(raw['reports']) == count
            agy_pages.clear()
            errors, pkgs = {}, []
            diags = candidate.run_chief_rollout(pkgs, errors, profile=profile, transport=transport, now=NOW)
            projected = sum(len(row['records']) for row in diags)
            print(f'{count} driver-shaped status files and rings -> {count} source reports, '
                  f'{projected} preview records, errors={errors}, durable={len(pkgs)}')
            assert len(diags) == 1 and diags[0]['home'] == 'pc-seven-gemini'
            assert projected == count and not errors
            assert not pkgs and not list((queue / 'packages').iterdir())
            snapshot, _ = candidate._chief_observation(raw, *agy, enforce_limits=False)
            records, _ = candidate._chief_project(*agy, None, snapshot, [], NOW,
                                                   enforce_limits=False)
            assert len(records) == count

            if count == 200:
                assert len(agy_pages) > 1
                print(f'PASS 200 finishes used {len(agy_pages)} production source pages')
            if count in (13, 33):
                try:
                    bounded, _ = candidate._chief_observation(raw, *agy)
                    candidate._chief_project(*agy, None, bounded, [], NOW)
                except ValueError as error:
                    expected = ('chief event budget exhausted' if count == 13
                                else 'chief snapshot stream limit')
                    assert str(error) == expected
                else:
                    raise AssertionError('the enabled path lost a capacity guard')
        print('PASS guard defaults still refuse 13 new builds and 33 snapshot streams')

        # The first rotated home consumes all 24 durable events before agy runs.
        legacy = new['homes'][(NOW // 10) % len(new['homes'])]
        assert legacy != agy
        raw = sample(*legacy)
        raw['reports'] = [sample(*legacy, 'COMPLETE', slug=f'budget-{i}')['reports'][0]
                          for i in range(12)]
        bounded, proofs = candidate._chief_observation(raw, *legacy)
        _, planned = candidate._chief_project(*legacy, None, bounded, [], NOW)
        assert len(planned) == candidate._CHIEF_EVENT_LIMIT == 24
        legacy_samples[legacy] = raw
        rows = [dict(proof, sequence=1, predecessor=None, issued_at=NOW - 1,
                     expires_at=NOW + 10) for _, proof in proofs]
        checkpoint, anchor = candidate._chief_checkpoint_paths(operator, '-'.join(legacy))
        checkpoint.unlink()
        candidate._chief_write(anchor, {'generation': 0, 'digest': None})
        synthetic = provision(operator, rows, homes=())
        log.write_text(''.join(rings[:33]))
        pkgs, errors = [], {}
        (preview,) = candidate.run_chief_rollout(pkgs, errors, profile=dict(new, policy=synthetic['policy']),
                                                 transport=transport, now=NOW)
        assert not errors, errors
        assert preview['home'] == 'pc-seven-gemini' and len(preview['records']) == 33
        assert len(pkgs) == len(list((queue / 'packages').iterdir())) == 12
        assert all((record['machine'], record['chief']) == legacy for record in pkgs)
        assert not (queue / 'chief-checkpoint-pc-seven-gemini.json').exists()
        assert not (operator / 'anchor-pc-seven-gemini.json').exists()
        print('PASS 24 durable gen-6 events followed by 33 agy previews, zero durable agy records')
