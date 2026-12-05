"""Registration-only filesystem checks for staged package inputs."""
import ast
import json
import socket
import subprocess
from pathlib import Path

DERIVED_MARKERS = ('events', 'attempts', 'job', 'intent', 'evidence', 'settled', 'awaiting_five', 'blocked')


def _kept_fields():
    """Read the registration allowlist literals without executing register.py."""
    try:
        tree = ast.parse(Path(__file__).with_name('register.py').read_text())
        fields = {}
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in ('PACKAGE_INPUTS', 'ORDER_INPUTS'):
                        value = ast.literal_eval(node.value)
                        if not isinstance(value, set) or not all(isinstance(x, str) for x in value):
                            return None
                        fields[target.id] = value
        return fields['PACKAGE_INPUTS'], fields['ORDER_INPUTS']
    except (OSError, SyntaxError, ValueError, TypeError, KeyError):
        return None


def _deps(w):
    return w.get('dependencies', [])


def _receipt_count(stage, order):
    """Only a verified grade suffix is removed by registration_inputs()."""
    deps = _deps(order)
    receipt = order.get('bound_dependencies')
    if stage != 'grade' or not isinstance(receipt, list) or not receipt:
        return len(deps)
    count = len(deps) - len(receipt)
    encode = lambda pair: json.dumps(pair, sort_keys=True, separators=(',', ':'))
    if count >= 0 and sorted(map(encode, deps[count:])) == sorted(map(encode, receipt)):
        return count
    return len(deps)


def _accepted_pin(record, fields):
    if fields is None:
        return False
    from conveyor import work_order_pin
    package_fields, order_fields = fields
    filtered = {k: v for k, v in record.items() if k in package_fields}
    filtered['work_orders'] = {
        stage: {k: (v[:_receipt_count(stage, order)] if k == 'dependencies' else v)
                for k, v in order.items() if k in order_fields}
        for stage, order in record.get('work_orders', {}).items()}
    if filtered.get('grade_follows'):
        filtered.setdefault('grade_folder', filtered['work_dir'].rstrip('/') + '-grade-' + filtered['package_id'])
    try:
        return record['work_order_pin'] in (
            work_order_pin(filtered),
            work_order_pin({k: v for k, v in filtered.items() if k != 'grade_folder'}))
    except (KeyError, TypeError, ValueError):
        return False


def local_machine():
    """Recognize the PC or a local interface on an existing pinned route.

    Interface inspection is local only. Unknown hosts, including the queue
    container, use the transport; local path existence never chooses the branch.
    """
    if socket.gethostname().split('.')[0] == 'bazzite-pc':
        return 'pc'
    from conveyor import LAN_HOSTS, TAILSCALE_HOSTS
    try:
        result = subprocess.run(['ip', '-j', 'address', 'show'], check=True,
                                capture_output=True, text=True, timeout=5)
        addresses = {address['local'] for interface in json.loads(result.stdout)
                     for address in interface.get('addr_info', [])}
        matches = {machine for routes in (LAN_HOSTS, TAILSCALE_HOSTS)
                   for machine, host in routes.items() if host.split('@')[-1] in addresses}
        return matches.pop() if len(matches) == 1 else None
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return None


def validate_registration(record, queue_root):
    """Raise ValueError listing stable registration defects without changing inputs."""
    root = Path(queue_root)
    orders = record.get('work_orders', {})
    defects = []
    def fail(code, stage, path, detail=''):
        defects.append(f"{code}: {stage} {path}" + (f" ({detail})" if detail else ''))

    # Derived state must be inspected before registration filters or pin handling.
    if 'work_order_pin' in record:
        fields = _kept_fields()
        package_fields, order_fields = fields if fields is not None else (set(DERIVED_MARKERS), set(DERIVED_MARKERS))
        marked = (any(k in record and k in package_fields for k in DERIVED_MARKERS) or
                  any(k in order and k in order_fields for order in orders.values() for k in DERIVED_MARKERS) or
                  not _accepted_pin(record, fields))
        # Cross-record pin reuse is checked against the queue, excluding this id.
        pin = record.get('work_order_pin')
        if not marked:
            for saved in (root / 'packages').glob('*.json'):
                try:
                    old = json.loads(saved.read_text())
                except (OSError, ValueError):
                    marked = True
                    break
                if not isinstance(old, dict):
                    marked = True
                    break
                if old.get('package_id') != record.get('package_id') and old.get('work_order_pin') == pin:
                    marked = True
                    break
        if marked:
            detail = '' if _accepted_pin(record, fields) else 'work_order_pin mismatch: submitted record differs from its pin'
            fail('derived-work-order-pin', 'record', 'work_order_pin', detail)

    # Inspect raw fields before registration_inputs drops order-level sandbox keys.
    if not isinstance(record.get('sandbox'), str) or not record['sandbox']:
        fail('missing-sandbox', 'record', 'sandbox', 'expected a non-empty string')
    for stage, order in orders.items():
        if 'sandbox' in order and order['sandbox'] is None:
            fail('missing-sandbox', stage, 'sandbox', 'null work-order sandbox')

    from conveyor import remote
    from lane_ctl import registration_staging
    cfg = {'op': 'external-probe', 'mode': 'registration-staging',
           'machine': record.get('machine', 'handheld'), 'record': record}
    if cfg['machine'] == local_machine():
        checked = registration_staging(cfg)
    else:
        checked = remote(cfg)
    if not checked.get('ok') or not isinstance(checked.get('defects'), list):
        fail('staging-unavailable', 'record', record['work_dir'], checked.get('reason', 'invalid observation'))
    else:
        defects.extend(checked['defects'])
    if defects:
        raise ValueError('registration refused: ' + '; '.join(defects))
