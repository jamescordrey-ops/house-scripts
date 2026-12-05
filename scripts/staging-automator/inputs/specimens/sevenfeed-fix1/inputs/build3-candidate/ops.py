"""Five's decisions, serialized with the conveyor: ops.py VERB ID --reason TEXT."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import time

import conveyor

SETTLED = ('accepted', 'rejected', 'cancelled')
RESUMABLE = ('queued', 'briefed', 'building', 'built', 'grading')
REVIEW_BASIS = 'operator-review-no-manifest'


def operate(verb, package_id, reason, root, *, operator_review_no_manifest=False):
    if not reason or not reason.strip():
        raise ValueError('reason must be non-empty')
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', package_id):
        raise ValueError('invalid package id')
    with open(root / 'drive.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = root / 'packages' / (package_id + '.json')
        p = json.loads(path.read_text())
        if p.get('package_id') != package_id:
            raise ValueError('record package id does not match requested id')
        state = p.get('state', 'queued')
        if state in SETTLED:
            raise ValueError('package is already settled: ' + state)
        if operator_review_no_manifest and verb not in ('accept', 'reject'):
            raise ValueError('operator review is only available for accept or reject')
        if verb in ('accept', 'reject'):
            if not p.get('awaiting_five') or state not in ('built', 'grading'):
                raise ValueError(verb + ' requires built or grading and awaiting_five')
            if operator_review_no_manifest:
                if 'deliverable_manifest' in p or 'deliverable_manifest_sha256' in p:
                    raise ValueError('operator review refused: manifest field present; use ordinary settlement')
            else:
                conveyor.recheck_settlement(p)
        elif verb == 'unblock':
            if state != 'blocked':
                raise ValueError('unblock requires blocked state')
        elif verb == 'cancel':
            orders = p.get('work_orders', {}).values()
            if any(w.get('intent') and not w.get('job') for w in orders):
                raise ValueError('cancel refused: unresolved launch intent')
            if any(w.get('state') == 'running' for w in orders):
                raise ValueError('cancel refused: work order in flight')
        else:
            raise ValueError('unknown operator verb')

        evidence = {'reason': reason, 'actor': 'five'}
        if verb == 'unblock':
            blocking = next((ev for ev in reversed(p.get('events', []))
                             if ev.get('event') == 'needs-Five'
                             and ev.get('state') == 'blocked'), {})
            state = blocking.get('previous_state')
            if state not in RESUMABLE:
                state = 'queued'
            for key in ('needs_five', 'blocked_reason', 'blocked_owner'):
                if key in p:
                    evidence[key] = p.pop(key)
            for w in p.get('work_orders', {}).values():
                if w.get('state') == 'blocked':
                    if w.get('job'):
                        w['state'] = 'running'
                    else:
                        w.pop('state', None)
        else:
            state = {'accept': 'accepted', 'reject': 'rejected', 'cancel': 'cancelled'}[verb]
            p['settled'] = {'verb': verb, 'reason': reason, 'at': time.time(), 'by': 'five'}
            if operator_review_no_manifest:
                p['settled']['settlement_basis'] = REVIEW_BASIS
                evidence.update(settlement_basis=REVIEW_BASIS, verb=verb)
            p.pop('awaiting_five', None)
            if verb == 'cancel':
                p.pop('needs_five', None)
        # event() writes through conveyor.atomic and appends the existing stream format.
        old_root = conveyor.ROOT
        try:
            conveyor.ROOT = root
            if p.get('driver') == conveyor.chief_ingest.DRIVER and state in SETTLED:
                conveyor.chief_ingest.close_event(
                    p, conveyor.event, conveyor.remote, state, 'operator-' + verb, **evidence)
            else:
                conveyor.event(p, state, 'operator-' + verb, **evidence)
        finally:
            conveyor.ROOT = old_root


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('verb', choices=('status', 'accept', 'reject', 'unblock', 'cancel'))
    parser.add_argument('package_id')
    parser.add_argument('--reason')
    parser.add_argument('--operator-review-no-manifest', action='store_true',
                        help='attest manual review of a parked legacy record with no manifest')
    args = parser.parse_args(argv)
    root = Path(os.environ.get('CONVEYOR_ROOT', '/srv/archive/windmill-stack/pilot/conveyor'))
    try:
        if args.verb == 'status':
            if args.operator_review_no_manifest:
                raise ValueError('operator review is only available for accept or reject')
            if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', args.package_id):
                raise ValueError('invalid package id')
            with open(root / 'drive.lock', 'a') as lock:
                fcntl.flock(lock, fcntl.LOCK_SH)
                record = json.loads((root / 'packages' / (args.package_id + '.json')).read_text())
            print(json.dumps({k: record.get(k, default) for k, default in (
                ('package_id', args.package_id), ('state', 'queued'), ('family', 'codex'),
                ('driver', 'conveyor'), ('built_by_five', False), ('awaiting_five', False))}, sort_keys=True))
            return 0
        operate(args.verb, args.package_id, args.reason, root,
                operator_review_no_manifest=args.operator_review_no_manifest)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(args.package_id + ': ' + args.verb)
    return 0


if __name__ == '__main__':
    sys.exit(main())
