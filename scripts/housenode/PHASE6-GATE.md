# Phase 6: the gate patch (for merge time)

Phase 4's `pageops.gate_decide` is the one decision point for every
commit-word click. In Phase 4 it refuses all of them. Phase 6 plugs
the ticket check into that same point; nothing bypasses it, and the
gate itself never spends a ticket (spending happens once, in
`tickets.guarded_pay`, before the executor's click).

## Before (Phase 4, pageops.py)

```python
def gate_decide(role, name, page_url, ticket=None):
    """Make the sole commit-click decision and retain its journal context."""
    commit = is_commit_control(role, name)
    allow = not commit
    reason = "not a commit control"
    if commit:
        # Phase 6: validate the ticket against this control and page here.
        # Until then even a supplied ticket cannot authorize a commit.
        reason = "commit control refused: tickets are not supported in Phase 4"
    return {"allow": allow, "reason": reason, "role": role, "name": name,
            "page": page_url, "commit": commit}
```

## After (Phase 6 merged)

The verb layer re-reads the amount off the page at click time and
passes it in as `amount_cents` (integer cents, or None when the read
failed). The decision for a commit control is delegated to
`tickets.gate_check`, which refuses on: no ticket, spent ticket,
expired ticket, wrong biller (host from `page_url`), and any amount
difference of a cent or more.

```python
def gate_decide(role, name, page_url, ticket=None, amount_cents=None):
    """Make the sole commit-click decision and retain its journal context."""
    commit = is_commit_control(role, name)
    allow = not commit
    reason = "not a commit control"
    if commit:
        import tickets
        check = tickets.gate_check(ticket, page_url, amount_cents)
        allow = check["allow"]
        reason = check["reason"]
    return {"allow": allow, "reason": reason, "role": role, "name": name,
            "page": page_url, "commit": commit,
            "ticket": ticket if commit else None}
```

Notes for whoever merges:

- `gate_check(None, url, amount)` refuses with "no ticket"; with
  `amount_cents=None` it refuses with "amount not read from the
  page". Refuse-all behavior is preserved when anything is missing.
- The return dict keeps Phase 4's keys and adds the ticket id on
  commit decisions, so the journal keeps the full context.
- `house pay` reaches the page only through this gate: its live
  executor (`_pay_commit` in house.py) raises a refusal until this
  patch is in and live grading has been done with James present.

## RESOLVED: spend-then-gate ordering

The earlier blocker (guarded_pay spent the ticket, then the commit
click went through `gate_decide` -> `gate_check` -> `check_ticket`,
which refuses spent tickets, so a live pay could never click) is
resolved by fixing the order inside `tickets.guarded_pay`:

1. the gate is consulted ONCE, while the ticket is still open
   (`guarded_pay(..., gate=callable)`; the callable takes
   `amount_cents` and returns a refusal string or None, and a
   refusal leaves the ticket open and the commit uncalled);
2. the ticket is spent, strictly before the click (double-pay guard);
3. the commit/executor click runs last and NEVER re-validates the
   ticket.

`house pay` builds that gate in `cmd_pay` from
`tickets.gate_check(ticket, page_url, amount)`. `_pay_commit` does
not call `gate_decide` or `gate_check`.

Merge instruction for pageops: `gate_decide` validates an OPEN ticket
at decision time for general page actions and never spends anything.
Paying happens only through `house pay`, which consults the gate once
before spending and whose executor click carries no ticket, because
the decision is already journaled.

`house pay` also checks that pageops is importable BEFORE calling
guarded_pay, so a missing executor never burns a ticket.
