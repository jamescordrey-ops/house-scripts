#!/usr/bin/env bash
# Touch the kick file on Five's VM over ssh. One attempt, no retry: a miss
# degrades to the 15 minute sweep. Config: /etc/doorbell/kick.env or ~/.config/doorbell/kick.env
for f in /etc/doorbell/kick.env "$HOME/.config/doorbell/kick.env"; do [ -r "$f" ] && . "$f"; done

# Register finished drops locally. A failed intake must still ring the doorbell.
/usr/bin/python3 - <<'BRIEFPY' || echo "doorbell: intake incomplete" >&2
import fcntl
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

BRIEFS = Path("/home/bazzite/codex-jobs/briefs")
FACTORY = Path("/home/bazzite/factory")
NAME = re.compile(r"brief-([a-z0-9][a-z0-9-]*)-(fix|verify-pr)-([0-9]+)\.md")
FIELD = re.compile(r"(project|kind|number|title|area|size)\s*:\s*(.*)", re.I)


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def row_for(body, match):
    project, kind, number = match.groups()
    identity = dict(project=project, kind=kind, number=int(number))
    fields, notes = {}, []
    in_notes = False
    for line in body.decode().splitlines():
        if in_notes:
            notes.append(line)
        elif line.strip().lower().startswith("notes:"):
            in_notes = True
            notes.append(line.split(":", 1)[1].strip())
        elif header := FIELD.fullmatch(line.strip()):
            key, value = header.group(1).lower(), header.group(2).strip()
            if key in identity:
                actual = int(value) if key == "number" and value.isascii() and value.isdigit() else value
                if actual != identity[key]:
                    raise ValueError("identity mismatch")
            fields[key] = value
    if not fields.get("title"):
        raise ValueError("missing title")
    row = dict(identity, title=fields["title"], area=fields.get("area", ""),
               notes="\n".join(notes).strip(), held=True)
    if fields.get("size"):
        row["size"] = fields["size"]
    return row


def highest_priority(queue):
    top = 0
    for line in queue.splitlines():
        try:
            top = max(top, int(json.loads(line).get("priority", 0)))
        except (ValueError, TypeError, AttributeError, OverflowError):
            continue
    try:
        batch = json.loads((FACTORY / "state" / "batch.json").read_bytes())
        if "ranges" in batch:
            bounds = [hi for lo, hi in batch["ranges"]]
        else:
            bounds = [part.strip().split("-")[-1] for part in batch["batch"].split(",") if part.strip()]
        return max([top] + [int(hi) for hi in bounds])
    except (FileNotFoundError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
        # The explicit hold also applies with a missing or damaged filter.
        return top


def publish(row, key, owner):
    queue = FACTORY / "queue.jsonl"
    receipts = FACTORY / ".doorbell-intake"
    receipts.mkdir(mode=0o700, exist_ok=True)
    sync_dir(FACTORY)
    pending = receipts / (key + ".pending")
    receipt = receipts / key
    if receipt.exists() and not pending.exists():
        return
    try:
        raw = queue.read_bytes()
        mode = stat.S_IMODE(queue.stat().st_mode)
    except FileNotFoundError:
        raw, mode = b"", 0o644
    row["priority"] = highest_priority(raw) + 1
    # A crash before rename leaves pending in place. Rebuild from the current
    # queue under its lock. After rename, the receipt survives even a queue pop.
    with pending.open("wb") as out:
        if os.geteuid() == 0:
            os.fchown(out.fileno(), owner.st_uid, owner.st_gid)
        os.fchmod(out.fileno(), mode | stat.S_IWUSR)
        out.write(raw)
        if raw and not raw.endswith(b"\n"):
            out.write(b"\n")
        out.write(json.dumps(row).encode() + b"\n")
        out.flush()
        os.fsync(out.fileno())
    receipt.touch(mode=0o600, exist_ok=True)
    sync_dir(receipts)
    os.replace(pending, queue)
    sync_dir(FACTORY)
    sync_dir(receipts)


def main():
    marker = BRIEFS / "status.txt"
    if not marker.is_file():
        return
    owner = FACTORY.stat()
    with (FACTORY / "queue.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.geteuid() == 0:
            os.fchown(lock.fileno(), owner.st_uid, owner.st_gid)
            os.fchmod(lock.fileno(), stat.S_IMODE(os.fstat(lock.fileno()).st_mode) | 0o600)
        if not marker.is_file():
            return
        mark = marker.stat()
        status = marker.read_text().strip()
        if not status or re.search(r"^\s*STATUS\s+BUSY\b", status, re.I | re.M):
            return
        attempted = False
        for brief in sorted(BRIEFS.iterdir()):
            match = NAME.fullmatch(brief.name)
            if not match or not brief.is_file():
                continue
            attempted = True
            try:
                body = brief.read_bytes()
                row = row_for(body, match)
                archived = brief.with_name(brief.name + ".registered")
                # Existing archives from the installed adapter are receipts too.
                if not archived.is_file() or archived.read_bytes() != body:
                    key = hashlib.sha256(brief.name.encode() + b"\0" + body).hexdigest()
                    publish(row, key, owner)
                brief.replace(archived)
            except (OSError, ValueError) as exc:
                print(f"doorbell: {brief.name} pending ({type(exc).__name__})", file=sys.stderr)
        if attempted and not any(NAME.fullmatch(p.name) for p in BRIEFS.iterdir()):
            current = marker.stat()
            if (mark.st_ino, mark.st_mtime_ns) == (current.st_ino, current.st_mtime_ns):
                dest = BRIEFS / "registered"
                dest.mkdir(exist_ok=True)
                marker.replace(dest / f"status-{mark.st_mtime_ns}.txt")


try:
    main()
except (OSError, ValueError) as exc:
    print(f"doorbell: intake deferred ({type(exc).__name__})", file=sys.stderr)
BRIEFPY
case "${KICK_MODE:-push}" in
  stream|both)
    echo "stream route: ring is in the log, VM listener pulls it"
    [ "$KICK_MODE" = stream ] && exit 0
    ;;
esac
exec ssh -o BatchMode=yes -o ConnectTimeout=6 -o StrictHostKeyChecking=accept-new \
  -o UserKnownHostsFile="${KICK_KNOWN_HOSTS:-$HOME/.ssh/known_hosts}" \
  ${KICK_KEY:+-i "$KICK_KEY" -o IdentitiesOnly=yes} -p "${KICK_PORT:-22}" \
  "${KICK_USER:-doorbell}@${KICK_HOST:-100.127.111.97}" "${KICK_REMOTE_CMD:-touch /var/lib/doorbell/kick}"
