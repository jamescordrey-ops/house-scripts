#!/usr/bin/env python3
"""Reconcile claimed dispatch receipts against recorded hook wakes."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile


JSON_WHITESPACE = re.compile(r"[ \t\r\n]*")


def confirmed_batches(hook_log):
    confirmed = set()
    with hook_log.open("rb") as log:
        for line in log:
            try:
                entry = json.loads(line.decode("utf-8"))
            except (ValueError, RecursionError):
                continue
            if not isinstance(entry, dict) or entry.get("outcome") != "wake":
                continue
            payload = entry.get("payload")
            if not isinstance(payload, dict):
                continue
            batch_ids = payload.get("batch_ids")
            if not isinstance(batch_ids, list) and isinstance(payload.get("lane_batch"), dict):
                # The VM hook wraps the lane batch when a scan shares the wake.
                batch_ids = payload["lane_batch"].get("batch_ids")
            if isinstance(batch_ids, list):
                confirmed.update(batch_id for batch_id in batch_ids if isinstance(batch_id, str))
    return confirmed


def delivered_receipt(source):
    # The caller has already validated a top-level object with a claimed status.
    # Scan its members to preserve the original text of every other value.
    decode = json.JSONDecoder().raw_decode
    position = JSON_WHITESPACE.match(source).end() + 1
    while True:
        key_start = JSON_WHITESPACE.match(source, position).end()
        key, key_end = decode(source, key_start)
        colon = JSON_WHITESPACE.match(source, key_end).end()
        value_start = JSON_WHITESPACE.match(source, colon + 1).end()
        _, value_end = decode(source, value_start)
        if key == "status":
            # Match json.loads when a top-level key appears more than once.
            status_start, status_end = value_start, value_end
        delimiter = JSON_WHITESPACE.match(source, value_end).end()
        if source[delimiter] == "}":
            break
        position = delimiter + 1
    return source[:status_start] + '"delivered"' + source[status_end:]


def write_receipt(path, source):
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=path.parent, delete=False
        ) as temp:
            temp_path = Path(temp.name)
            temp.write(source.encode("utf-8"))
        os.replace(temp_path, path)
        temp_path = None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def receipt_paths(state_dir):
    # Check that the state directory itself is readable, even with no receipts.
    with os.scandir(state_dir):
        pass
    receipts_dir = state_dir / "receipts"
    if receipts_dir.is_symlink():
        raise OSError(f"Receipt directory is a symbolic link: {receipts_dir}")
    try:
        return sorted(
            (path for path in receipts_dir.iterdir() if path.name.endswith(".json")),
            key=lambda path: path.stem,
        )
    except FileNotFoundError:
        return []


def reconcile(paths, confirmed, dry_run):
    report = {"acked": [], "left_claimed": [], "already_delivered": 0, "skipped": []}
    for path in paths:
        receipt_id = path.stem
        try:
            if path.is_symlink() or not path.is_file():
                report["skipped"].append(receipt_id)
                continue
            source = path.read_bytes().decode("utf-8")
            receipt = json.loads(source)
        except (OSError, ValueError, RecursionError):
            report["skipped"].append(receipt_id)
            continue

        # The original dispatcher can write a delivered receipt with no batch_ids.
        status = receipt.get("status") if isinstance(receipt, dict) else None
        if status == "delivered":
            report["already_delivered"] += 1
            continue
        batch_ids = receipt.get("batch_ids") if isinstance(receipt, dict) else None
        if (
            status != "claimed"
            or not isinstance(batch_ids, list)
            or receipt_id not in batch_ids
            or not all(isinstance(batch_id, str) for batch_id in batch_ids)
        ):
            report["skipped"].append(receipt_id)
            continue
        if not confirmed.issuperset(batch_ids):
            report["left_claimed"].append(receipt_id)
            continue
        if not dry_run:
            try:
                write_receipt(path, delivered_receipt(source))
            except OSError:
                report.setdefault("write_failed", []).append(receipt_id)
                continue
        report["acked"].append(receipt_id)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--hook-log", required=True, type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        paths = receipt_paths(args.state_dir)
        confirmed = confirmed_batches(args.hook_log)
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 1
    report = reconcile(paths, confirmed, args.dry_run)
    print(json.dumps(report))
    return int(bool(report.get("write_failed")))


if __name__ == "__main__":
    sys.exit(main())
