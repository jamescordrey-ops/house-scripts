#!/usr/bin/env python3
"""Validate staged pins; read-only, offline. Does not register this package."""
import hashlib
import json
from pathlib import Path


EMBEDDED_PINS = {
    'build-brief.md': '4b57e42e8d0ee81aecc25b53b7c597ba2b913244094f85fa2170f66121007e0d',
    'grade-brief.md': '4d8dddffaac7bb5bfda06447714e4381ff67f233602e92099d7f67f65b135922',
    'AUDIT-BRIEF.md': 'cb2350de3fe8b18b04d38ceea6e5db294594649b17c85e7db93e907c3f0486df',
    'EVIDENCE-FLEET-RULES.md': '191883d3b72fcf48fb1253e30998085d6bfe4e80be51679e9ed02f83bdb8b9a5',
    'EVIDENCE-LANE-QUEUE.md': '3a7714df56b898ddbfc8c4fd396e889b308c5a1ce7df608f253e4772dca8aafb',
}


def main():
    root = Path(__file__).resolve().parent
    spec = json.loads((root/'registration-spec.json').read_text())
    pins = {}
    for dependency in spec['work_orders']['build']['dependencies']:
        pins.setdefault(dependency['path'], set()).add(dependency['sha256'])
    for name, pin in EMBEDDED_PINS.items():
        pins.setdefault(name, set()).add(pin)

    results = []
    for name, expected in pins.items():
        actual = None
        errors = []
        try:
            actual = hashlib.sha256((root/name).read_bytes()).hexdigest()
        except OSError as exc:
            errors.append(type(exc).__name__)
        if len(expected) > 1:
            errors.append('conflicting pins')
        pin = sorted(expected) if len(expected) > 1 else next(iter(expected))
        row = {'path': name, 'expected': pin, 'actual': actual,
               'passed': not errors and actual == pin}
        if errors:
            row['error'] = ', '.join(errors)
        results.append(row)
    print(json.dumps({'run': len(results), 'passed': sum(r['passed'] for r in results),
                      'checks': results}, indent=2))
    return 0 if all(r['passed'] for r in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
