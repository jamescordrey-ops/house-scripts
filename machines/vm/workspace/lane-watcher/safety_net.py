#!/usr/bin/env python3
"""Read-only safety net. Used by fallback sweep and disabled hourly agent cron."""
import argparse
import json
from pathlib import Path
import time

from dispatch import receipt_members


def inspect(directory, now=None):
    now = time.time() if now is None else now
    directory = Path(directory)
    issues = []
    try:
        hb = json.loads((directory/'heartbeat.json').read_text())
        if now-hb['time'] > 180:
            issues.append('watcher heartbeat stale over 180s')
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        issues.append('watcher heartbeat missing or unreadable')
    failures = {}
    log_unreadable = False
    try:
        with (directory/'events.jsonl').open('rb') as f:
            for line in f:
                try:
                    row = json.loads(line.decode('utf-8'))
                    age = now - row['time']
                    if age <= 3600 and row['action'] == 'source-unreadable':
                        source = row['source']
                        if not isinstance(source, str):
                            raise ValueError('invalid source')
                        failures[source] = failures.get(source, 0) + (age <= 900)
                except (ValueError, KeyError, TypeError, RecursionError):
                    log_unreadable = True
    except OSError:
        log_unreadable = True
    if log_unreadable:
        issues.append('event log missing or unreadable')
    try:
        streaks = json.loads((directory/'fail-streaks.json').read_text())
    except (OSError, ValueError, RecursionError):
        streaks = {}
    saved = {source for source, count in streaks.items() if type(count) is int and count >= 3
             } if isinstance(streaks, dict) else set()
    for source, count in failures.items():
        # Transient reads only count as degraded after three failures in 15 minutes.
        if source in saved or count >= 3:
            issues.append('source had repeated read failures in last hour: '+source)
    for source in sorted(saved - failures.keys()):
        issues.append('source has an uncleared read failure streak: '+source)

    claimed = set()
    delivered = set()
    for path in sorted((directory/'receipts').glob('*.json')):
        try:
            if not path.is_file():
                raise ValueError('receipt is not a regular file')
            receipt = json.loads(path.read_text())
            if not isinstance(receipt, dict):
                raise ValueError('receipt is not an object')
        except (OSError, ValueError, RecursionError):
            issues.append('wake receipt unreadable or malformed: '+path.name)
            continue
        if receipt.get('status') == 'claimed':
            claimed.update(receipt_members(path, receipt))
        elif receipt.get('status') == 'delivered':
            delivered.update(receipt_members(path, receipt))
    for batch_id in sorted(claimed - delivered):
        issues.append('wake delivery uncertain; reconcile batch '+batch_id)
    try:
        state = json.loads((directory/'state.json').read_text())
        for job in state.get('grade_dispatch', {}).values():
            if job['phase'] in ('claimed', 'uncertain'):
                issues.append('grade launch uncertain; reconcile unit '+job['attempts'][-1]['unit'])
    except FileNotFoundError:
        pass
    except (OSError, ValueError, IndexError, KeyError, TypeError, AttributeError, RecursionError):
        issues.append('grade dispatch state unreadable')
    return issues


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--state-dir', default=str(Path.home()/'.local/state/lane-watcher'))
    args=ap.parse_args()
    print(json.dumps({'issues': inspect(args.state_dir)}))

if __name__=='__main__':
    main()
