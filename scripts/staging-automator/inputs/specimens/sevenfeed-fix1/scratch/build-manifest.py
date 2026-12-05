"""Freeze the exact deploy-time receipt bytes using the reviewed build inputs."""
import hashlib
import json
import os
from pathlib import Path

import conveyor as c

root = Path(__file__).resolve().parents[1]
scratch = root / 'scratch'
gen6 = (root / 'EVIDENCE-gen6-receipts.json').read_bytes()
assert len(gen6) == 39076
assert hashlib.sha256(gen6).hexdigest() == '0c60bfcebb56dc7fc079faeafe037cff3057df2b581431f97cf6c238fb4f4706'
manifest = json.loads(gen6)
assert len(manifest['receipts']) == 57
assert json.dumps(manifest, sort_keys=True).encode() == gen6
census = (scratch / 'census-1.tsv').read_bytes()
assert (scratch / 'census-2.tsv').read_bytes() == census
assert hashlib.sha256(census).hexdigest() == '8b5aa9ac7bc83e3d467a0073fe4be1f5af227975e539a0fab1a119c077e9d96c'
stamps = [stamp for stamp, state in (line.split('\t') for line in census.decode().splitlines())
          if state == 'finished']
assert len(stamps) == len(set(stamps)) == 5 and stamps == sorted(stamps)
home, _ = c.chief_ingest.HOMES[c.chief_ingest.AGY_HOME]
rings = {}
for line in (scratch / 'pc-watcher-check.txt').read_text().splitlines():
    prefix, sep, relative = line.partition(f' RING pc file {home}/')
    if sep and relative.removesuffix('/status.txt') in stamps:
        rings.setdefault(relative.removesuffix('/status.txt'), int(prefix.split()[0].split('.')[0]))
assert set(rings) == set(stamps)
issued = max(rings.values())
# Every stream starts at sequence 1 under the new home's virgin anchor.
folder = os.open(root / 'inputs/agy-jobs-sample', c.chief_ingest._AGY_DIR_FLAGS)
try:
    reports = [c.chief_ingest._agy_job_at(folder, stamp, home, c.chief_ingest._SourceBudget())
               for stamp in stamps]
finally:
    os.close(folder)
snap, proofs = c._chief_observation({'reports': reports}, *c.chief_ingest.AGY_HOME)
assert [stamp for stamp, _ in proofs] == stamps
old_ids = {row['package_id'] for row in manifest['receipts']}
for _, proof in proofs:
    assert proof['package_id'] not in old_ids
    new = dict(proof, sequence=1, predecessor=None,
               issued_at=issued, expires_at=issued + c._CHIEF_RECEIPT_AGE)
    assert c._chief_receipt(new, proof, None, issued)['sequence'] == 1
    manifest['receipts'].append(new)
payload = json.dumps(manifest, sort_keys=True).encode()
(root / 'GEN7-RECEIPTS-MANIFEST.json').write_bytes(payload)
print(f"{len(payload)} bytes, {len(manifest['receipts'])} receipts, SHA-256 {hashlib.sha256(payload).hexdigest()}")
print(f'New receipt epoch {issued} through {issued + c._CHIEF_RECEIPT_AGE} (exclusive)')
