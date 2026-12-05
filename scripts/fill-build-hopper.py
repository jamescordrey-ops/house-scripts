#!/usr/bin/env python3
"""Stage a build locally, verify its pass receipt and register it with the queue."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


REGISTER = '/srv/archive/windmill-stack/pilot/conveyor/source/conveyor/register.py'


def fill(spec, submission, output, automator, registrar):
    record = json.loads(submission.read_bytes())
    order = record['work_orders']['build']
    work_dir = order.get('work_dir', record.get('work_dir'))
    if (record.get('driver') != 'external'
            or not isinstance(work_dir, str) or not work_dir
            or Path(work_dir).resolve() != output.resolve()):
        raise ValueError('hopper needs an external work order for the staged output')
    # The automator publishes to a new directory. Serialize first-time publishers.
    # Lock the existing directory without adding a carrier or modifying the seal.
    fd = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if not output.exists():
            subprocess.run([sys.executable, str(automator), str(spec), '--output', str(output)], check=True)
    finally:
        os.close(fd)
    raw = (output / 'STAGING-PASS.json').read_bytes()
    receipt = json.loads(raw)
    manifest = (output / 'BASELINE.sha256').read_bytes()
    seal = {'sha256': hashlib.sha256(raw).hexdigest(), 'brief_sha256': order['brief_sha256'],
            'manifest_sha256': hashlib.sha256(manifest).hexdigest()}
    if (receipt.get('tool') != 'staging-automator' or receipt.get('package') != record['package_id']
            or receipt.get('manifest') != 'BASELINE.sha256' or receipt.get('brief_check', {}).get('result') != 'pass'
            or any(receipt.get(key) != seal[key] for key in ('brief_sha256', 'manifest_sha256'))):
        raise ValueError('hopper refused: staged receipt does not match work order')
    payload = json.dumps({'submission': record, 'seal': seal})
    reply = subprocess.run(registrar, input=payload, text=True, capture_output=True, check=True)
    saved = json.loads(reply.stdout)
    if saved['package_id'] != record['package_id'] or saved['staging_seal'] != seal or not saved['attempt_id']:
        raise ValueError('hopper refused: registration reply does not match staged package')
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('spec', type=Path)
    parser.add_argument('submission', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--automator', required=True, type=Path,
                        help='path to the installed receipt-emitting stage_package.py')
    args = parser.parse_args()
    try:
        saved = fill(args.spec, args.submission, args.output, args.automator,
                     ['ssh', '-o', 'BatchMode=yes', 'thinkcentre-ts', 'python3', REGISTER, '--hopper'])
        print(json.dumps(saved))
    except (AttributeError, KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        print(f'hopper refused: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
