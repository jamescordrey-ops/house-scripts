#!/usr/bin/env python3
"""Local durable hook outbox. Claim BEFORE the nontransactional runtime wake.

Uncertain claims are never retried automatically. Safety-net reports them.
"""
import argparse
import json
from pathlib import Path
import re
import sys
from lane_watcher import atomic, sync_directory


BATCH_ID = re.compile(r'[A-Za-z0-9_-]+')


def valid_batch_id(value):
    return isinstance(value, str) and BATCH_ID.fullmatch(value) is not None


def receipt_members(path, receipt):
    # Older receipts listed the burst too, but committed just their own ID.
    ids = receipt.get('batch_ids') if receipt.get('burst_claim') is True else None
    if isinstance(ids, list) and path.stem in ids and all(map(valid_batch_id, ids)):
        return ids
    return [path.stem]


def prepare(directory):
    directory = Path(directory)
    json.loads((directory / 'state.json').read_text())
    config = json.loads((directory / 'runtime-config.json').read_text())
    if (not isinstance(config, dict) or config.get('shadow') is not False
            or config.get('hooks_transferred') is not True):
        return None
    receipts = directory / 'receipts'
    receipts.mkdir(exist_ok=True)
    claimed = set()
    for path in receipts.glob('*.json'):
        claimed.add(path.stem)
        try:
            receipt = json.loads(path.read_text()) if path.is_file() else None
        except (OSError, ValueError, RecursionError):
            continue
        if isinstance(receipt, dict) and receipt.get('status') in ('claimed', 'delivered'):
            claimed.update(receipt_members(path, receipt))

    batches = []
    for path in sorted((directory / 'outbox').glob('*.json')):
        try:
            if not valid_batch_id(path.stem):
                raise ValueError('invalid batch filename')
            if path.stem in claimed:
                continue
            if not path.is_file():
                raise ValueError('outbox entry is not a regular file')
            batch = json.loads(path.read_text())
            if (not isinstance(batch, dict) or not valid_batch_id(batch.get('id'))
                    or not isinstance(batch.get('events'), dict)
                    or not isinstance(batch.get('instructions'), str)):
                raise ValueError('invalid batch')
        except (OSError, ValueError, RecursionError):
            print(f'Skipping unreadable or malformed outbox entry {path.name!r}', file=sys.stderr)
            continue
        # Older outboxes can use a filename different from the payload ID.
        if batch['id'] in claimed:
            continue
        batches.append(batch)
        claimed.add(batch['id'])
    if not batches:
        return None
    # One runtime wake for the entire burst, including backlog.
    ids = [b['id'] for b in batches]
    payload = {'batch_ids': ids, 'state_file': str(directory / 'state.json'),
               'events': {k: e for b in batches for k, e in b['events'].items()},
               'instructions': batches[0]['instructions']}
    # The lead receipt commits the burst in one rename. The reconciler
    # already confirms a receipt only once all of its batch_ids were woken.
    claim = {'status': 'claimed', 'batch_ids': ids}
    if len(ids) > 1:
        claim['burst_claim'] = True
    atomic(receipts / (ids[0] + '.json'), claim)
    sync_directory(receipts)
    sync_directory(directory)
    return payload


def acknowledge(directory, ids):
    # Keep the lead claim until every other receipt has been written, and
    # retain its membership for reconciliation and partial acknowledgments.
    for batch_id in reversed(ids):
        if not valid_batch_id(batch_id):
            raise ValueError('invalid batch ID')
        path = Path(directory) / 'receipts' / (batch_id + '.json')
        delivered = {'status': 'delivered'}
        try:
            receipt = json.loads(path.read_text())
        except (OSError, ValueError, RecursionError):
            receipt = None
        members = receipt_members(path, receipt) if isinstance(receipt, dict) else []
        if len(members) > 1:
            delivered['batch_ids'] = members
            delivered['burst_claim'] = True
        atomic(path, delivered)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['prepare','ack'])
    ap.add_argument('--state-dir', required=True)
    args = ap.parse_args()
    if args.mode == 'prepare':
        payload = prepare(args.state_dir)
        if payload is not None:
            print(json.dumps(payload))
    else:
        acknowledge(args.state_dir, json.loads(sys.stdin.read())['batch_ids'])

if __name__ == '__main__':
    main()
