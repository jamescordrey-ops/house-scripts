"""retirement: the login_pick retirement gate's bookkeeping (Phase 5).

login_pick.py is the FSSA fallback driver. It retires only after the
general driver (site_login) has carried FSSA for a clean 30 days.
This module is the counting core and nothing else: pure functions over
a small state dict and journal-like records. It reads no files and
touches no desktop. In production Five records the clock start in the
journal and on the FSSA card; this module only does the arithmetic.

Clock state:
    {"started_on": "YYYY-MM-DD" | None,
     "status": "not_started" | "counting" | "ready",
     "misses": [{"on": "YYYY-MM-DD", "reason": str}, ...]}
"""
from datetime import date as Date, datetime

FSSA_ACCOUNTS = ("user@example.com", "family@example.com")
DAYS_REQUIRED = 30
SIGNINS_REQUIRED = 3          # per FSSA account, by a driver other than login_pick
RETIRING_DRIVER = "login_pick"
FSSA_SITE = "fssa"


def _day(value) -> str:
    """YYYY-MM-DD for a date, datetime, or ISO string."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, Date):
        return value.isoformat()
    return Date.fromisoformat(str(value)[:10]).isoformat()


def new_clock() -> dict:
    return {"started_on": None, "status": "not_started", "misses": []}


def start_clock(state: dict, on_date, grading_passed) -> dict:
    """Start the 30-day count. Refused (ValueError) unless grading
    passed is exactly True: the clock must not run on a stack Five has
    not signed off. Returns a new state."""
    if grading_passed is not True:
        raise ValueError("the retirement clock starts only after "
                         "grading has passed")
    new = dict(state)
    new["started_on"] = _day(on_date)
    new["status"] = "counting"
    new["misses"] = list(state.get("misses", []))
    return new


def record_miss(state: dict, on_date, reason: str) -> dict:
    """A miss (wrong-account pair, fallback to login_pick, red FSSA
    canary) restarts the clock from the miss date: 30 clean days must
    follow it. The miss is kept in the list for the record. Before the
    clock has started a miss is logged but there is nothing to
    restart. Returns a new state."""
    new = dict(state)
    new["misses"] = list(state.get("misses", [])) + [
        {"on": _day(on_date), "reason": reason}]
    if state.get("status") in ("counting", "ready"):
        new["started_on"] = _day(on_date)
        new["status"] = "counting"
    return new


def _record_day(record: dict):
    for key in ("on", "at", "date"):
        if record.get(key):
            return _day(record[key])
    return None


def evaluate(records: list, on_date, state: dict = None) -> dict:
    """Is the gate clean, and has it been long enough?

    `records` are journal-like dicts:
      {kind: "sign_in", account, driver, wrong_pair: bool}
      {kind: "fallback", driver: "login_pick"}
      {kind: "canary", site: "fssa", green: bool}
    Only records on or after started_on (and not after on_date) count,
    which is how a restart forgets the misses before it. A record with
    no date (`on`/`at`/`date`) is counted, since it cannot be placed.
    started_on comes from `state` when given; without it, from the
    earliest dated record.

    Clean (clean_so_far) needs, in that window: at least 3 sign-ins
    per FSSA account by a driver other than login_pick, zero
    wrong_pair sign-ins, zero fallback records, and every FSSA canary
    green. ready = clean and 30 days elapsed. `misses` lists the
    reasons; `signins_enough` says whether the count alone is short.
    """
    today = _day(on_date)
    if state is not None:
        started = _day(state["started_on"]) if state.get(
            "started_on") else None
    else:
        dated = [d for d in (_record_day(r) for r in records) if d]
        started = min(dated) if dated else None

    def in_window(record):
        day = _record_day(record)
        if day is None:
            return True
        return (started is None or day >= started) and day <= today

    window = [r for r in records if in_window(r)]
    signins = {account: 0 for account in FSSA_ACCOUNTS}
    misses = []
    for record in window:
        kind, day = record.get("kind"), _record_day(record) or "undated"
        if kind == "sign_in":
            if record.get("wrong_pair"):
                misses.append(f"wrong-account pair sign-in "
                              f"({record.get('account')}) on {day}")
            if (record.get("account") in signins
                    and record.get("driver") != RETIRING_DRIVER):
                signins[record["account"]] += 1
        elif kind == "fallback":
            misses.append(f"fallback to {record.get('driver', RETIRING_DRIVER)}"
                          f" on {day}")
        elif kind == "canary" and record.get("site") == FSSA_SITE:
            if not record.get("green"):
                misses.append(f"FSSA canary not green on {day}")

    enough = all(n >= SIGNINS_REQUIRED for n in signins.values())
    clean = enough and not misses
    elapsed = ((Date.fromisoformat(today) - Date.fromisoformat(started))
               .days if started else 0)
    return {
        "clean_so_far": clean,
        "signins": signins,
        "signins_enough": enough,
        "misses": misses,
        "started_on": started,
        "days_elapsed": elapsed,
        "days_required": DAYS_REQUIRED,
        "ready": clean and elapsed >= DAYS_REQUIRED,
    }
