#!/usr/bin/env python3
"""Approval tickets for house payments.

Five creates tickets by convention from James's yes, preserving his exact
text. One yes = one ticket for one payment. Tickets expire after 60 minutes
and are single-use. The tool re-reads the page amount at pay time and refuses
if it differs by even one cent. A ticket guards against mistakes; it is not
a security boundary.

Ordering inside guarded_pay (fixed; do not reorder):
  1. the gate decision, made while the ticket is still open;
  2. the spend, strictly before the click, so a failed click or crash
     cannot cause a retry to double-pay;
  3. the click (commit), last.
The ticket is never re-validated after the spend: the commit/executor
click must not call check_ticket or the gate again, because the ticket is
spent by then and the decision has already been made and journaled.
"""

import fcntl
import json
import os
import re
import secrets
import tempfile
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

EXPIRY_S = 3600


class Refused(Exception):
    """A ticket cannot be spent; reason contains the refusal text."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def _store_dir(store_dir):
    if store_dir is not None:
        return Path(store_dir)
    return Path(os.environ.get(
        "HOUSE_TICKETS_DIR", Path.home() / ".local/share/house/tickets"))


def _now(now):
    if now is None:
        return datetime.now(timezone.utc)
    if not isinstance(now, datetime):
        return datetime.fromtimestamp(now, timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _cents(cents):
    if type(cents) is not int or cents < 0:
        raise ValueError("amount_cents must be a non-negative integer")
    return cents


def _write_ticket(ticket, store_dir):
    directory = _store_dir(store_dir)
    directory.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=directory,
                prefix=".ticket-", suffix=".tmp", delete=False) as out:
            temp_path = Path(out.name)
            json.dump(ticket, out, indent=2)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp_path, directory / (ticket["id"] + ".json"))
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def parse_amount(text):
    """Parse dollar text without floating point rounding or loose grouping."""
    if not isinstance(text, str) or re.fullmatch(
            r"\$?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,2})?",
            text) is None:
        raise ValueError("invalid dollar amount")
    dollars, _, fraction = text.lstrip("$").replace(",", "").partition(".")
    return int(dollars) * 100 + int(fraction.ljust(2, "0"))


def format_amount(cents):
    """Format integer cents as dollars with exactly two decimal places."""
    dollars, fraction = divmod(_cents(cents), 100)
    return f"{dollars}.{fraction:02d}"


def create_ticket(host, amount_cents, yes_text, created_by="five", now=None,
                  store_dir=None):
    created = _now(now)
    ticket = {
        "id": "tkt_" + secrets.token_hex(6),
        "host": host.strip().lower(),
        "amount_cents": _cents(amount_cents),
        "yes_text": yes_text,
        "yes_at": created.isoformat(),
        "created_at": created.isoformat(),
        "expires_at": (created + timedelta(seconds=EXPIRY_S)).isoformat(),
        "created_by": created_by,
        "status": "open",
        "spent_at": None,
        "spent_note": None,
    }
    _write_ticket(ticket, store_dir)
    return ticket


def load_ticket(ticket_id, store_dir=None):
    if not isinstance(ticket_id, str) or re.fullmatch(
            r"tkt_[0-9a-f]{12}", ticket_id) is None:
        return None
    try:
        path = _store_dir(store_dir) / (ticket_id + ".json")
        ticket = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return ticket if isinstance(ticket, dict) else None


def list_tickets(store_dir=None):
    directory = _store_dir(store_dir)
    tickets = []
    for path in directory.glob("tkt_*.json"):
        ticket = load_ticket(path.stem, store_dir=directory)
        if ticket is not None:
            tickets.append(ticket)
    return sorted(tickets, key=lambda ticket: ticket["created_at"])


def check_ticket(ticket, host, amount_cents, now=None):
    if ticket is None:
        return "no ticket"
    if ticket["status"] == "spent":
        return "ticket already spent"
    expires = datetime.fromisoformat(ticket["expires_at"].replace("Z", "+00:00"))
    if _now(now) >= expires:
        return "ticket expired"
    if ticket["host"].lower() != host.strip().lower():
        return f"wrong biller: ticket is for {ticket['host']}, page is {host}"
    if amount_cents != ticket["amount_cents"]:
        return (f"amount differs: ticket is ${format_amount(ticket['amount_cents'])}, "
                f"page reads ${format_amount(amount_cents)}")
    return None


def spend_ticket(ticket_id, note=None, now=None, store_dir=None):
    directory = _store_dir(store_dir)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ticket = load_ticket(ticket_id, store_dir=directory)
        spent = _now(now)
        refusal = check_ticket(
            ticket, ticket["host"] if ticket else "",
            ticket["amount_cents"] if ticket else 0, now=spent)
        if refusal is not None:
            raise Refused(refusal)
        ticket["status"] = "spent"
        ticket["spent_at"] = spent.isoformat()
        ticket["spent_note"] = note
        _write_ticket(ticket, directory)
    return ticket


def gate_check(ticket_id, page_url, amount_cents, now=None, store_dir=None):
    if amount_cents is None:
        reason = "amount not read from the page"
    else:
        host = urllib.parse.urlparse(page_url).hostname or ""
        reason = check_ticket(load_ticket(ticket_id, store_dir=store_dir),
                              host, amount_cents, now=now)
    return {"allow": reason is None, "reason": reason or "ok",
            "ticket": ticket_id or None}


def guarded_pay(ticket_id, host, read_amount, commit, now=None, store_dir=None,
                dry_run=False, gate=None):
    """Pay once: gate (ticket open), then spend, then commit.

    gate, if given, is a callable taking amount_cents and returning a
    refusal string or None. It is consulted exactly once, before the
    spend; a refusal leaves the ticket open and commit uncalled.
    """
    ticket = load_ticket(ticket_id, store_dir=store_dir)
    amount = read_amount()
    refusal = check_ticket(ticket, host, amount, now=now)
    if refusal is not None:
        return {"ok": False, "refused": refusal, "ticket_spent": False}
    if gate is not None:
        refusal = gate(amount)
        if refusal is not None:
            return {"ok": False, "refused": refusal, "ticket_spent": False}
    if dry_run:
        return {"ok": True, "dry_run": True, "ticket_spent": False}
    try:
        spend_ticket(ticket_id, now=now, store_dir=store_dir)
    except Refused as exc:
        return {"ok": False, "refused": exc.reason, "ticket_spent": False}
    try:
        commit()
    except Exception as exc:
        return {"ok": False, "error": str(exc), "ticket_spent": True}
    return {"ok": True, "ticket_spent": True, "amount_cents": amount}
