"""On ThinkCentre: python3 register.py package.json. The flow reads this queue."""
import fcntl
import json
from pathlib import Path
import sys
from conveyor import validate, atomic, work_order_pin, verify_manifest, reject_credential_fields
from registration_validator import validate_registration

# A registration is configuration, not an import of authoritative runtime state.
PACKAGE_INPUTS = {
    'package_id', 'driver', 'family', 'built_by_five', 'requires_owner',
    'safety_path', 'machine', 'sandbox', 'model', 'effort', 'timeout_s',
    'grade_follows', 'seat_pool', 'work_dir', 'grade_folder', 'brief_path',
    'work_order_pin', 'chief_eligible', 'consumer', 'six_plan',
}
ORDER_INPUTS = {
    'family', 'model', 'effort', 'timeout_s', 'work_dir', 'job_root',
    'job_started_at', 'brief_path', 'brief_sha256', 'dependencies',
    'result_paths', 'manifest_path', 'manifest_sha256', 'sandbox',
}


def registration_inputs(submitted):
    if 'family' in submitted or submitted.get('driver', 'conveyor') in ('conveyor', 'external'):
        # Preserve registration's credential-field refusal even for unknown keys.
        reject_credential_fields(submitted)
    p = {k: v for k, v in submitted.items() if k in PACKAGE_INPUTS}
    p['work_orders'] = orders = {}
    if 'consumer' in p or 'six_plan' in p:
        reject_credential_fields(submitted)
    for stage, order in submitted['work_orders'].items():
        if stage not in ('build', 'grade'):
            raise ValueError('unsupported work order stage')
        w = orders[stage] = {k: v for k, v in order.items() if k in ORDER_INPUTS}
        if p.get('consumer') != 'six' and p.get('chief_eligible') is not True:
            w.pop('sandbox', None)
        receipt = order.get('bound_dependencies')
        if stage == 'grade' and isinstance(receipt, list) and receipt:
            # A copied record's driver-bound suffix is not a new grade input.
            # Match the same full pairs, including multiplicity, as work_order_pin.
            deps = w['dependencies']
            count = len(deps) - len(receipt)
            encode = lambda pair: json.dumps(pair, sort_keys=True, separators=(',', ':'))
            if count < 0 or sorted(map(encode, deps[count:])) != sorted(map(encode, receipt)):
                raise ValueError('grade dependency binding receipt mismatch')
            w['dependencies'] = deps[:count]
    return p


root = Path('/srv/archive/windmill-stack/pilot/conveyor')
submitted = json.loads(Path(sys.argv[1]).read_text())
# Rebase placement (ADDENDUM-3): the validator inspects the RAW submission,
# before registration_inputs() filtering drops derived-state markers.
validate_registration(submitted, root)
p = registration_inputs(submitted)
validate(p)
# New registrations opt into C3. Existing snapshots retain their old shape.
if p['grade_follows']:
    p.setdefault('grade_folder', p['work_dir'].rstrip('/') + '-grade-' + p['package_id'])
    # Preserve explicitly selected isolated grade folders.
    # Legacy submissions receive exactly the C3 default.
pin = work_order_pin(p)
if 'work_order_pin' in p and p['work_order_pin'] != pin:
    # Carried pre-C3 pins omit grade_folder. Accept that exact projection,
    # then store the newly minted C3 pin below for all lifecycle checks.
    legacy = {k: v for k, v in p.items() if k != 'grade_folder'}
    if p['work_order_pin'] != work_order_pin(legacy):
        raise ValueError('work_order_pin mismatch: submitted record differs from its pin')
p['work_order_pin'] = pin
validate(p)
if 'manifest_path' in p['work_orders']['build']:
    verify_manifest(p)
    p['state'] = 'built'
with open(root / 'drive.lock', 'a') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    path = root / 'packages' / (p['package_id'] + '.json')
    if path.exists():
        raise ValueError('package already registered; existing records are never overwritten')
    if 'state' not in p:
        p['state'] = 'queued'
    atomic(path, p)
print(p['package_id'])
