#!/usr/bin/env python3
"""Read-only per-machine chief-source probe for a trusted, pinned conveyor.py."""
import argparse
import ast
from pathlib import Path
import sys

_CHIEFS = ('seven', 'eight', 'nine', 'ten')
_MAX_SOURCE = 16 * 1024 * 1024


def load_embedded(source):
    """Load only the trusted embedded literal, not the outer controller."""
    with source.open('rb') as stream:
        raw = stream.read(_MAX_SOURCE + 1)
    if len(raw) > _MAX_SOURCE:
        raise ValueError('conveyor source too large')
    matches = []
    for node in ast.parse(raw, filename=str(source)).body:
        if (isinstance(node, ast.Assign)
                and any(isinstance(item, ast.Name) and item.id == 'CHIEF_INGEST_CODE' for item in node.targets)):
            if not isinstance(node.value, ast.Constant) or type(node.value.value) is not str:
                raise ValueError('embedded collector is not a literal')
            matches.append(ast.literal_eval(node.value))
    if len(matches) != 1:
        raise ValueError('expected one embedded collector')
    namespace = {'__name__': 'trusted_chief_ingest_probe'}
    exec(compile(matches[0], 'chief_ingest.py', 'exec', dont_inherit=True), namespace)
    return namespace


def use_fixture_paths(namespace, root, machine):
    """Rebase pinned constants without substituting live paths or their spelling."""
    root = root.resolve(strict=True)
    if root == Path('/') or not root.is_dir():
        raise ValueError('fixture root must be a dedicated directory')

    def rebase(original):
        path = Path(original)
        if not path.is_absolute() or '..' in path.parts:
            raise ValueError('expected absolute pinned path')
        target = root / path.relative_to('/')
        # Keep the lexical path for the test; only reject an escaping fixture.
        if not target.resolve().is_relative_to(root):
            raise ValueError('fixture escapes root')
        return str(target)

    homes = namespace['HOMES']
    for chief in _CHIEFS:
        original, key = homes[machine, chief]
        homes[machine, chief] = (rebase(original), key)
    ring_logs = namespace['RING_LOG']
    ring_logs[machine] = rebase(ring_logs[machine])


def snapshot_counts(snapshot):
    skipped = snapshot.get('skipped', {'reports': [], 'launches': []})
    if (type(skipped) is not dict
            or set(skipped) not in ({'reports', 'launches'},
                                    {'reports', 'launches', 'launches_invalid_dir'})):
        raise ValueError('invalid skip diagnostics')
    reports, launches = skipped['reports'], skipped['launches']
    invalid_dirs = skipped.get('launches_invalid_dir', [])
    if (type(reports) is not list or any(type(path) is not str for path in reports)
            or any(type(lines) is not list
                   or any(type(line) is not int or line < 1 for line in lines)
                   or lines != sorted(set(lines)) for lines in (launches, invalid_dirs))
            or not set(invalid_dirs).issubset(launches)
            or type(snapshot.get('launches')) is not list
            or type(snapshot.get('reports')) is not list):
        raise ValueError('invalid skip diagnostics')
    return (len(reports), len(launches), len(launches) - len(invalid_dirs),
            len(invalid_dirs), len(snapshot['launches']), len(snapshot['reports']))


def probe(namespace, machine):
    collected = []
    operation = namespace['bounded_lane_operation']
    for chief in _CHIEFS:
        reply = operation({'op': 'chief-stream-read', 'machine': machine,
                           'chief': chief, 'bounded': True})
        snapshot = reply.get('snapshot')
        found = isinstance(snapshot, dict)
        counts = None
        if found:
            try:
                counts = snapshot_counts(snapshot)
            except ValueError:
                found = False
        collected.append((f'{machine}/{chief}', found, counts))

    # Identify scans the pinned ring only. The carrier path is never opened
    # or appended; it only passes existing identity validation.
    home, _ = namespace['HOMES'][machine, _CHIEFS[0]]
    reply = operation({'op': 'chief-stream-ring', 'machine': machine,
                       'chief': _CHIEFS[0], 'bounded': True, 'phase': 'identify',
                       'stream': 'probe-only', 'path': str(Path(home) / 'probe-only' / 'CHIEF-REPORT'),
                       'epoch_ms': 0})
    collected.append((f'{machine}/ring', bool(namespace['_ring_identity'](reply.get('identity'))), None))
    return collected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('conveyor', type=Path, help='trusted local pinned conveyor.py (embedded code executes)')
    parser.add_argument('--machine', choices=('handheld', 'pc'), default='handheld',
                        help='probe only local pins for this machine (default: handheld)')
    parser.add_argument('--fixture-root', type=Path, help='use a safe rebased synthetic tree instead of normal pins')
    args = parser.parse_args(argv)
    try:
        namespace = load_embedded(args.conveyor)
        if args.fixture_root is not None:
            use_fixture_paths(namespace, args.fixture_root, args.machine)
        outcomes = probe(namespace, args.machine)
    except (OSError, ValueError, SyntaxError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        print('Probe could not load the trusted source or fixture pins.', file=sys.stderr)
        return 2
    for target, found, counts in outcomes:
        suffix = ''
        if counts is not None:
            reports, launches, format_only, invalid_dirs, operative, operative_reports = counts
            suffix = (f' (skipped reports={reports}, launches={launches}, '
                      f'launch_format={format_only}, launch_invalid_dir={invalid_dirs}, '
                      f'launches_collected={operative}, reports_collected={operative_reports})')
        print(f"{target}: {'collected' if found else 'unavailable'}{suffix}")
    return 0 if all(found for _, found, _ in outcomes) else 1


if __name__ == '__main__':
    raise SystemExit(main())
