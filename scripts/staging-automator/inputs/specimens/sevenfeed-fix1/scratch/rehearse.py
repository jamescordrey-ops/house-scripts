"""Exercise the complete gen-7 pin and scratch-only durable enablement."""
import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

import conveyor as c
from tests.test_chief_ingest_enablement import sample

root = Path(__file__).resolve().parents[1]
gen6 = (root / 'EVIDENCE-gen6-receipts.json').read_bytes()
gen7 = (root / 'GEN7-RECEIPTS-MANIFEST.json').read_bytes()
manifest = json.loads(gen7)
assert manifest['receipts'][:57] == json.loads(gen6)['receipts']
profile = c.CHIEF_ROLLOUT_PROFILE
assert profile['policy'] == hashlib.sha256(gen7).hexdigest()
agy = c.chief_ingest.AGY_HOME
home = c.chief_ingest.HOMES[agy][0]
rows = manifest['receipts'][57:]
now = max(r['issued_at'] for r in rows) + 1
fd = os.open(root / 'inputs/agy-jobs-sample', c.chief_ingest._AGY_DIR_FLAGS)
try:
    raw = {'reports': [c.chief_ingest._agy_job_at(fd, row['stream'], home,
                                                 c.chief_ingest._SourceBudget())
                       for row in rows]}
finally:
    os.close(fd)
assert c._chief_observation(raw, *agy)[1] == tuple(
    (row['stream'], {k: v for k, v in row.items()
                     if k not in ('sequence', 'predecessor', 'issued_at', 'expires_at')})
    for row in rows)

legacy = c.CHIEF_GEN6_HOMES
samples = {pair: sample(*pair) for pair in legacy}
samples[agy] = raw
calls = []


def transport(request):
    calls.append(request)
    assert request['op'] == 'chief-stream-read', request
    return {'snapshot': copy.deepcopy(samples[request['machine'], request['chief']])}


with tempfile.TemporaryDirectory(prefix='rehearsal-', dir=root / 'scratch') as scratch_dir:
    scratch = Path(scratch_dir)
    op, queue = scratch / 'operator', scratch / 'queue'
    op.mkdir(mode=0o700)
    queue.mkdir(mode=0o700)
    (queue / 'packages').mkdir()
    manifest_file = op / 'receipts.json'

    with patch.object(c, 'ROOT', queue), patch.object(c, 'CHIEF_OPERATOR_ROOT', op):
        for pair in legacy:
            snapshot, proofs = c._chief_observation(samples[pair], *pair)
            assert not proofs
            label = '-'.join(pair)
            path, anchor = c._chief_checkpoint_paths(op, label)
            checkpoint = {'generation': 1, 'home': label, 'policy_generation': 6,
                          'at': now - 60, 'snapshot': snapshot, 'receipts': {},
                          'operative_reports': {}, 'new_ring_authorities': {}}
            c._chief_write(path, checkpoint)
            c._chief_write(anchor, {'generation': 1, 'digest': c._chief_sha(checkpoint)})
        agy_label = '-'.join(agy)
        checkpoint, anchor = c._chief_checkpoint_paths(op, agy_label)
        c._chief_write(anchor, {'generation': 0, 'digest': None})
        legacy_paths = [path for path in (*op.iterdir(), *queue.iterdir())
                        if path.is_file() and path != anchor]
        before = {path: path.read_bytes() for path in legacy_paths}
        virgin = anchor.read_bytes()
        packages = []

        def run(candidate):
            calls.clear()
            errors = {}
            diagnostics = c.run_chief_rollout(packages, errors, profile=candidate,
                                              transport=transport, now=now)
            return diagnostics, errors

        manifest_file.write_bytes(gen7)
        manifest_file.chmod(0o600)
        old_pin = dict(profile, policy=hashlib.sha256(gen6).hexdigest())
        assert run(old_pin) == ([], {'chief-ingest': 'chief protected receipt policy unavailable'})
        assert not calls and not packages and not checkpoint.exists()
        print('PASS old gen-6 pin refused exact gen-7 bytes before any source read')

        preview, errors = run(profile)
        assert not errors and len(calls) == 7
        assert len(preview) == 1 and preview[0]['home'] == agy_label
        assert preview[0]['records'] == {r['package_id']: 'built' for r in rows}
        assert preview[0]['unqualified'] == 0 and preview[0]['rings'] == []
        assert not packages and not list((queue / 'packages').iterdir())
        assert not checkpoint.exists() and anchor.read_bytes() == virgin
        assert all(path.read_bytes() == body for path, body in before.items())
        assert not list(op.glob('quarantine-*')) and not list(op.glob('trusted-prior-*'))
        print('PASS shipped mixed rollout read all seven homes, previewed five, wrote zero records or offers')
        print('PASS six established gen-6 checkpoints and six anchors stayed byte-identical')

        enabled = dict(profile, home_overrides={**profile['home_overrides'],
                                                agy: {'ingest': 'enabled'}})

        def replace_manifest(obj):
            payload = json.dumps(obj, sort_keys=True).encode()
            manifest_file.write_bytes(payload)
            return dict(enabled, policy=hashlib.sha256(payload).hexdigest())

        tampered = copy.deepcopy(manifest)
        tampered['receipts'][-1]['projection_digest'] = '0' * 64
        _, errors = run(replace_manifest(tampered))
        refused = {'chief-pc-seven-gemini': 'chief observation receipt unavailable or unqualified'}
        assert errors == refused and not checkpoint.exists() and not packages
        assert anchor.read_bytes() == virgin
        print('PASS tampered proof refused under its own valid manifest pin')

        manifest_file.write_bytes(gen7)
        assert run(enabled) == ([], {})
        first = json.loads(checkpoint.read_bytes())
        assert first['policy_generation'] == 7
        assert set(first['receipts']) == {r['stream'] for r in rows}
        assert len(packages) == len(list((queue / 'packages').iterdir())) == 5
        assert all(p['state'] == 'built' for p in packages)
        assert not list(op.glob('pending-*'))
        assert all(path.read_bytes() == body for path, body in before.items())
        print('PASS scratch-only durable rehearsal committed five built records and the gen-7 checkpoint')

        changed = copy.deepcopy(raw)
        changed['reports'][-1]['carriers']['transcript.txt'][2] = 'e' * 64
        samples[agy] = changed
        _, proofs = c._chief_observation(changed, *agy)
        newer = copy.deepcopy(manifest)
        newer['receipts'][-1] = dict(proofs[-1][1], sequence=2, predecessor=c._chief_sha(rows[-1]),
                                    issued_at=now, expires_at=now + c._CHIEF_RECEIPT_AGE)
        assert run(replace_manifest(newer)) == ([], {})
        latest = {p: p.read_bytes() for p in (checkpoint, anchor, *(queue / 'packages').iterdir())}
        current = json.loads(latest[checkpoint])
        assert current['receipts'][rows[-1]['stream']]['sequence'] == 2

        samples[agy] = raw
        manifest_file.write_bytes(gen7)
        assert run(enabled) == ([], refused)
        assert all(path.read_bytes() == body for path, body in latest.items())
        assert all(path.read_bytes() == body for path, body in before.items())
        print('PASS replayed sequence-1 receipt refused after a valid sequence-2 advance')
