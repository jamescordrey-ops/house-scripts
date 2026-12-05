#!/usr/bin/python3
"""canary: the daily health check of the house control stack (Phase 5).

A canary run keeps one question honest: does each site we sign in to
still behave the way its card says? Sign-in drift (a popup row that
moved, a session that no longer carries, a marker that vanished) is
caught by this daily check before a real job trips over it.

Two halves live here. The offline half is pure bookkeeping and a
dry-run planner. The live half (`--live`) is real: for every site due
today it PROBES the signed-in check, and only on the signed-out branch
it SIGNS IN through `house login` (full fill and submit when the card
has an account, a map-only check when it has none). A live run clicks
and types on the real desktop, through house's own driver and lease;
this file never touches a credential and never submits anything
itself.

    python3 canary.py --plan     read the book (read-only), print the
                                 plan report as JSON on stdout
    python3 canary.py --live     probe each due site and, when signed
                                 out, sign in; print the run summary
                                 as JSON and journal every site

`--plan` only READS the cards, the book state, and the lease; it
never imports house.py. A completed live run exits 0 even when
individual sites stop (the stops are in the summary and the journal).

Exit codes: 0 done, 3 usage error.
"""
import argparse
import contextlib
import io
import json
import os
import re
import sys
import time
from datetime import date as Date, datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:  # no cards readable; --plan says so and plans nothing
    yaml = None

# Same path and env convention as house.py, so the canary and the
# front door always look at the same book and the same lease.
HOUSE_HOME = Path(os.environ.get(
    "HOUSE_HOME", Path.home() / ".local/share/house"))
BOOK_DIR = HOUSE_HOME / "book"
SITES_DIR = BOOK_DIR / "sites"
BOOK_STATE = BOOK_DIR / "state.json"
LEASE_FILE = HOUSE_HOME / "desktop.lease"

# Sites that are checked weekly (Mondays) instead of daily, because a
# sign-in poke against them is not free: banks lock accounts on odd
# traffic, and the FSSA portal's own rule is "one failed submit, then
# stop". The FSSA host is grounded in the live card
# (book/sites/fssabenefits.in.gov.yaml; house.py FSSA_HOST). No bank
# card exists in the book yet, so bank hosts are caught by the name
# rule in _looks_like_bank() until one is added; when the Northwest
# Bank card lands, either its host goes in this set or the card sets
# `canary_cadence: weekly` (the card field always wins).
DEFAULT_WEEKLY_HOSTS = frozenset({"fssabenefits.in.gov"})

CADENCES = ("daily", "weekly")
PROBE_RESULTS = ("signed_in", "signed_out", "timed_out", "unknown")
MONDAY = 0


# ------------------------------------------------------------ cadence


def _looks_like_bank(host: str, card) -> bool:
    """A bank by its card (family or name says bank) or its host."""
    card = card or {}
    text = " ".join(str(card.get(k, "")) for k in ("family", "name"))
    return "bank" in text.lower() or "bank" in host.lower()


def classify_cadence(host: str, card) -> str:
    """'daily' or 'weekly' for one site. The card's own
    `canary_cadence` wins (so James can tighten or loosen one site
    without a code change); else banks and FSSA are weekly; else
    daily. An unrecognised card value is ignored, not trusted."""
    card = card if isinstance(card, dict) else {}
    chosen = str(card.get("canary_cadence", "")).strip().lower()
    if chosen in CADENCES:
        return chosen
    if host in DEFAULT_WEEKLY_HOSTS or _looks_like_bank(host, card):
        return "weekly"
    return "daily"


def due_today(host: str, card, date) -> bool:
    """Daily sites are always due; weekly sites only on Monday. One
    daily timer is enough because this filter sits inside the run."""
    if classify_cadence(host, card) == "daily":
        return True
    return _as_date(date).weekday() == MONDAY


def _as_date(value) -> Date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, Date):
        return value
    return Date.fromisoformat(str(value)[:10])


# ------------------------------------------------------------ session aging


def apply_probe_result(state: dict, host: str, result: str,
                       at_iso: str) -> dict:
    """Record one Phase 2 probe result for a host and return the new
    state (the input is not mutated). Tracks how long a session lasts:
      signed_in after anything but signed_in -> a new session began:
          signed_in_first_seen = now, expiry_first_seen cleared.
      signed_out right after signed_in -> that session just ended:
          expiry_first_seen = now (signed_in_first_seen is kept).
    A repeat signed_in changes neither. timed_out and unknown say
    nothing about the session, so they leave the aging alone. Other
    keys on the entry (status/at/signals/demotions) are untouched."""
    if result not in PROBE_RESULTS:
        raise ValueError(f"unknown probe result {result!r}")
    new = {h: dict(entry) if isinstance(entry, dict) else entry
           for h, entry in state.items()}
    entry = new.setdefault(host, {})
    previous = entry.get("last_probe_result")
    if result == "signed_in" and previous != "signed_in":
        entry["signed_in_first_seen"] = at_iso
        entry["expiry_first_seen"] = None
    elif result == "signed_out" and previous == "signed_in":
        entry["expiry_first_seen"] = at_iso
    entry["last_probe_at"] = at_iso
    entry["last_probe_result"] = result
    return new


def session_lifetime_s(state: dict, host: str):
    """Seconds one session lasted (first seen signed in to first seen
    expired), or None until both are known."""
    entry = state.get(host) or {}
    start, end = entry.get("signed_in_first_seen"), entry.get(
        "expiry_first_seen")
    if not start or not end:
        return None
    return int((datetime.fromisoformat(end)
                - datetime.fromisoformat(start)).total_seconds())


# ------------------------------------------------------------ branch and drift


def decide_branch(card, probe_result: str) -> dict:
    """Which half of the canary runs for a site.
      signed_in                      -> probe_only (just confirm it)
      signed_out/timed_out/unknown   -> map_only (map the popup rows,
                                        no pick, no submit)
    A card with NO signed_in block is the sewage case: its session
    never carries, so it is map_only every day and that is normal.
    It is marked expected_permanent so the report never calls it
    drift or a broken session."""
    card = card if isinstance(card, dict) else {}
    if not card.get("signed_in"):
        return {"branch": "map_only", "expected_permanent": True}
    if probe_result == "signed_in":
        return {"branch": "probe_only", "expected_permanent": False}
    return {"branch": "map_only", "expected_permanent": False}


def compare_offsets(last_good: dict, current: dict) -> list:
    """Drift entries for every popup-row offset that moved since the
    driver last used it: [{field, was, now}, ...], sorted by field.
    A key that appeared or vanished counts (the missing side is
    None)."""
    drift = []
    for field in sorted(set(last_good) | set(current)):
        was, now = last_good.get(field), current.get(field)
        if was != now:
            drift.append({"field": field, "was": was, "now": now})
    return drift


# ------------------------------------------------------------ report


def _entry_status(entry: dict) -> str:
    """skipped | drift | no_session | ok. A skip is never a failure;
    a permanent map-only site is never no_session."""
    if entry.get("skipped"):
        return "skipped"
    if entry.get("drift"):
        return "drift"
    if (entry.get("branch") == "map_only"
            and not entry.get("expected_permanent")):
        return "no_session"
    return "ok"


def build_report(entries: list, at_iso: str):
    """(report dict, plain-text lines) from per-site entries
    {host, branch, probe_result, drift, skipped, skip_reason}.
    `needs_attention` counts drift and lost sessions only. Skipped
    sites are listed as skipped and are not failures: the desktop was
    simply busy and they run next time."""
    rows = []
    for entry in entries:
        row = dict(entry)
        row["drift"] = list(entry.get("drift") or [])
        row["skipped"] = bool(entry.get("skipped"))
        row["status"] = _entry_status(row)
        rows.append(row)
    counts = {key: sum(1 for r in rows if r["status"] == key)
              for key in ("ok", "skipped", "drift", "no_session")}
    report = {
        "at": at_iso,
        "total": len(rows),
        "counts": counts,
        "needs_attention": counts["drift"] + counts["no_session"],
        "entries": rows,
    }
    lines = [f"canary {at_iso}: {len(rows)} site(s), "
             f"{counts['ok']} ok, {counts['skipped']} skipped, "
             f"{counts['drift']} drift, {counts['no_session']} "
             f"without a session"]
    for row in rows:
        host = row.get("host", "?")
        if row["status"] == "skipped":
            lines.append(f"  {host}: skipped ({row.get('skip_reason')})")
        elif row["status"] == "drift":
            moved = ", ".join(f"{d['field']} {d['was']}->{d['now']}"
                              for d in row["drift"])
            lines.append(f"  {host}: DRIFT {moved}")
        elif row["status"] == "no_session":
            lines.append(f"  {host}: {row.get('branch')} "
                         f"(probe {row.get('probe_result')}): no session")
        else:
            note = (" (session never carries here; expected)"
                    if row.get("expected_permanent") else "")
            lines.append(f"  {host}: {row.get('branch')} ok{note}")
    return report, lines


# ------------------------------------------------------------ lease and plan


def _lock_inodes() -> set:
    """(major, minor, inode) of every file holding an flock right
    now, read from /proc/locks. Raises OSError where that is not
    available."""
    held = set()
    for line in Path("/proc/locks").read_text().splitlines():
        parts = line.split()
        if "FLOCK" not in parts:
            continue
        for part in parts:
            bits = part.split(":")
            if len(bits) == 3:
                try:
                    held.add((int(bits[0], 16), int(bits[1], 16),
                              int(bits[2])))
                except ValueError:
                    continue
    return held


def lease_held(lease_path) -> bool:
    """True when the desktop lease is held right now. READ-ONLY: it
    never takes the lock, not even for an instant, so a canary check
    cannot make a real driver's acquire fail. The lease is an flock
    (house.py Lease), and the kernel lists live flocks in
    /proc/locks, which dies with the holder. Where /proc/locks is
    unreadable it falls back to the holder record in the file (set
    while held, emptied on release) plus a pid-alive check."""
    path = Path(lease_path)
    try:
        st = path.stat()
    except OSError:
        return False
    try:
        key = (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino)
        return key in _lock_inodes()
    except OSError:
        pass
    try:
        record = json.loads(path.read_text() or "{}")
    except (OSError, ValueError):
        return False
    pid = record.get("pid") if isinstance(record, dict) else None
    if not isinstance(pid, int):
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def plan_run(cards: dict, state: dict, date, lease_is_held: bool) -> list:
    """The dry-run plan: report-ready entries for every site due on
    `date`, sorted by host. Lease held -> every due site is a skipped
    entry ('lease held'), never a failure. Free -> each due site gets
    its branch from its last known probe result (unknown when the
    book has none yet, which plans map_only)."""
    entries = []
    for host in sorted(cards):
        card = cards[host]
        if not due_today(host, card, date):
            continue
        if lease_is_held:
            entries.append({
                "host": host, "branch": None, "probe_result": None,
                "drift": [], "skipped": True,
                "skip_reason": "lease held"})
            continue
        probe = (state.get(host) or {}).get("last_probe_result") \
            or "unknown"
        choice = decide_branch(card, probe)
        entries.append({
            "host": host, "branch": choice["branch"],
            "expected_permanent": choice["expected_permanent"],
            "probe_result": probe, "drift": [], "skipped": False,
            "skip_reason": None})
    return entries


# ------------------------------------------------------------ the book (read-only)


def load_cards(sites_dir: Path = None) -> dict:
    """host -> card for every readable card file. Read-only; a card
    that does not parse is left out rather than guessed at."""
    sites_dir = sites_dir or SITES_DIR
    cards = {}
    if yaml is None or not sites_dir.is_dir():
        return cards
    for path in sorted(sites_dir.glob("*.yaml")):
        try:
            card = yaml.safe_load(path.read_text()) or {}
        except (OSError, yaml.YAMLError):
            continue
        if isinstance(card, dict):
            cards[path.stem] = card
    return cards


def load_state(state_path: Path = None) -> dict:
    state_path = state_path or BOOK_STATE
    try:
        data = json.loads(state_path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# ------------------------------------------------------------ live run

LIVE_OUTCOMES = ("signed_in", "signed_in_after_login", "mapped",
                 "stopped", "skipped")
OK_OUTCOMES = ("signed_in", "signed_in_after_login", "mapped")


def _run_stamp(at_iso: str) -> str:
    """YYYYMMDD-HHMMSS from an ISO timestamp."""
    try:
        moment = datetime.fromisoformat(str(at_iso).replace("Z", "+00:00"))
        return moment.strftime("%Y%m%d-%H%M%S")
    except ValueError:
        digits = re.sub(r"\D", "", str(at_iso))
        return f"{digits[:8]}-{digits[8:14]}"


def _card_account(card):
    card = card if isinstance(card, dict) else {}
    return card.get("account_user") or card.get("account")


def _mirror_hint(entry: dict, probe_result: str, verdict: dict,
                 at_iso: str) -> dict:
    """house.set_hint / house.demote_hint semantics, for the hosts
    where house login will not run (so it cannot do them itself)."""
    entry = dict(entry)
    if probe_result == "signed_in":
        entry.update(status="signed_in", at=at_iso)
        if verdict.get("signals") is not None:
            entry["signals"] = verdict["signals"]
    elif probe_result == "signed_out" and \
            entry.get("status") == "signed_in":
        entry.update(status="stale", at=at_iso,
                     demotions=int(entry.get("demotions", 0)) + 1)
    return entry


def _login_outcome(record) -> tuple:
    """(outcome, reason) for a house login record."""
    record = record if isinstance(record, dict) else {}
    kind, reason = record.get("outcome"), record.get("reason")
    if kind == "signed_in":
        return ("signed_in_after_login" if record.get("submitted")
                else "signed_in"), reason
    if kind == "mapped":
        return "mapped", reason
    if kind == "lease_busy":
        return "skipped", reason
    return "stopped", reason or f"house login ended: {kind}"


def _live_entry(host, card, state, planned, at_iso, *, probe_fn,
                login_fn, map_fn, save_fn) -> dict:
    """Run one due site. Returns the summary entry; never raises for
    a driver or save failure."""
    out = {"host": host, "branch": None, "probe_result": None,
           "outcome": "stopped", "reason": "", "expected_permanent": False,
           "login_run_id": None}
    if planned.get("skipped"):
        out.update(outcome="skipped", reason=planned.get("skip_reason"))
        return out

    verdict = {}
    if card.get("signed_in"):
        try:
            verdict = probe_fn(host, card) or {}
            probe_result = verdict.get("state")
            if probe_result not in PROBE_RESULTS:
                probe_result = "unknown"
        except Exception as exc:  # one site never kills the run
            out.update(probe_result="unknown", branch="probe_only",
                       outcome="stopped", reason=str(exc))
            _save_probe(host, state, "unknown", {}, at_iso, save_fn,
                        mirror=True)
            return out
        out["probe_result"] = probe_result
        choice = decide_branch(card, probe_result)
        out["expected_permanent"] = choice["expected_permanent"]
        if probe_result == "signed_in":
            out.update(branch="probe_only", outcome="signed_in",
                       reason="signed-in check passed")
            err = _save_probe(host, state, probe_result, verdict, at_iso,
                              save_fn, mirror=True)
            if err:
                out.update(outcome="stopped", reason=err)
            return out
        if probe_result != "signed_out":
            out.update(branch="probe_only", outcome="stopped",
                       reason=f"probe {probe_result}")
            err = _save_probe(host, state, probe_result, verdict, at_iso,
                              save_fn, mirror=True)
            if err:
                out.update(reason=err)
            return out
    else:
        # The sewage case: no signed_in block, the session never
        # carries, so the site is permanently on the signed-out branch.
        probe_result = "signed_out"
        choice = decide_branch(card, probe_result)
        out.update(probe_result=probe_result,
                   expected_permanent=choice["expected_permanent"])

    # Signed-out branch: sign in when the card has an account, else map.
    has_account = bool(_card_account(card))
    out["branch"] = "login" if has_account else "map_only"
    err = _save_probe(host, state, probe_result, verdict, at_iso,
                      save_fn, mirror=not has_account)
    if err:
        out.update(outcome="stopped", reason=err)
        return out
    try:
        record = (login_fn if has_account else map_fn)(host, card)
    except Exception as exc:
        out.update(outcome="stopped", reason=str(exc))
        return out
    record = record if isinstance(record, dict) else {}
    outcome, reason = _login_outcome(record)
    if not has_account and outcome == "signed_in":
        outcome = "stopped"  # a map-only check never signs in
        reason = reason or "map-only check ended unexpectedly"
    out.update(outcome=outcome, reason=reason,
               login_run_id=record.get("run_id"))
    return out


def _save_probe(host, state, probe_result, verdict, at_iso, save_fn,
                mirror) -> str:
    """Compute and save the host's new book entry. Returns an error
    string if the save failed, else ''. `state` is updated in place
    so later steps see what was saved."""
    entry = apply_probe_result(state, host, probe_result,
                               at_iso)[host]
    if mirror:
        entry = _mirror_hint(entry, probe_result, verdict, at_iso)
    try:
        save_fn(host, entry)
    except Exception as exc:
        return f"could not save book state: {exc}"
    state[host] = entry
    return ""


def run_live(cards, state, on_date, lease_is_held, *, probe_fn,
             login_fn, map_fn, save_fn, journal_fn, at_iso) -> dict:
    """The live canary, all side effects injected. Per due site:
    probe, then (signed out only) login or map. Book state is saved
    for a host BEFORE house login runs for it, and the hint mirror is
    only applied where house login will not run. One journal record
    per due site, skipped ones included. Returns the summary."""
    state = {h: dict(e) if isinstance(e, dict) else e
             for h, e in (state or {}).items()}
    stamp = _run_stamp(at_iso)
    entries = []
    for planned in plan_run(cards, state, on_date, lease_is_held):
        host = planned["host"]
        t0 = time.monotonic()
        entry = _live_entry(
            host, cards[host] if isinstance(cards[host], dict) else {},
            state, planned, at_iso, probe_fn=probe_fn,
            login_fn=login_fn, map_fn=map_fn, save_fn=save_fn)
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        record = {
            "house": 1, "command": "canary", "run_id": f"{stamp}-{host}",
            "ts": at_iso, "agent": "canary", "site": host,
            "ok": entry["outcome"] in OK_OUTCOMES,
            "outcome": entry["outcome"], "reason": entry["reason"],
            "branch": entry["branch"],
            "probe_result": entry["probe_result"],
            "expected_permanent": entry["expected_permanent"],
            "login_run_id": entry["login_run_id"],
            "elapsed_ms": elapsed_ms}
        try:
            journal_fn(record)
        except Exception as exc:
            entry["journal_error"] = str(exc)
        entries.append(entry)
    counts = {key: sum(1 for e in entries if e["outcome"] == key)
              for key in LIVE_OUTCOMES}
    return {"house": 1, "command": "canary", "mode": "live",
            "at": at_iso, "total": len(entries), "counts": counts,
            "entries": entries}


# ------------------------------------------------------------ real adapters


def _house():
    """Lazy import of house.py (this file's own directory). Kept out
    of the top level so --plan and the offline tests never need it."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import house
    return house


def _real_probe(host: str, card: dict) -> dict:
    """The site_login probe, with the same arguments house login
    builds from the card's signed_in block."""
    house = _house()
    test = card.get("signed_in") or {}
    probe_args = ["--url",
                  test.get("probe_url") or card.get("entry_url")
                  or f"https://{host}/",
                  "--probe-only",
                  "--expect-url", str(test.get("url_contains", "")),
                  "--expect-markers",
                  ",".join(test.get("markers") or [])]
    run = house.run_driver("site_login", probe_args, 45.0)
    if run.get("timed_out"):
        return {"state": "timed_out"}
    return run.get("verdict") or {"state": "unknown"}


def _real_login(host: str, card: dict, map_only: bool) -> dict:
    """One `house login` run, in-process; returns its record."""
    house = _house()
    ns = argparse.Namespace(
        url=card.get("entry_url") or f"https://{host}/", url_flag=None,
        account=None if map_only else _card_account(card),
        submit=not map_only, map_only=map_only, keep_tab=False,
        raise_chrome=False, wait=0, timeout=100)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = house.cmd_login(ns)
    for line in reversed(buf.getvalue().splitlines()):
        try:
            parsed = json.loads(line)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return {"outcome": "error",
            "reason": f"house login printed no verdict (exit {rc})",
            "run_id": None}


def _real_save(host: str, entry: dict) -> None:
    """Replace just this host's entry in the CURRENT state file (house
    login may have written other hosts or hints since we started)."""
    state = load_state()
    state[host] = entry
    BOOK_DIR.mkdir(parents=True, exist_ok=True)
    fd = os.open(BOOK_STATE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(state, fh, indent=1)
        fh.write("\n")


def _real_journal(record: dict) -> str:
    journal_dir = HOUSE_HOME / "journal"
    month = journal_dir / datetime.now().strftime("%Y-%m")
    month.mkdir(parents=True, exist_ok=True)
    for folder in (HOUSE_HOME, journal_dir, month):
        os.chmod(folder, 0o700)
    path = month / f"{record['run_id']}-{record['command']}.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(record, fh, indent=1)
        fh.write("\n")
    return str(path)


def execute_live() -> int:
    now = datetime.now(timezone.utc)
    summary = run_live(
        load_cards(), load_state(), now.date(), lease_held(LEASE_FILE),
        probe_fn=_real_probe,
        login_fn=lambda host, card: _real_login(host, card, False),
        map_fn=lambda host, card: _real_login(host, card, True),
        save_fn=_real_save, journal_fn=_real_journal,
        at_iso=now.isoformat(timespec="seconds"))
    print(json.dumps(summary, indent=1))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0])
    parser.add_argument("--plan", action="store_true",
                        help="print the dry-run plan report as JSON "
                             "(reads the book, changes nothing)")
    parser.add_argument("--live", action="store_true",
                        help="real run: probe each due site and, "
                             "on the signed-out branch, sign in "
                             "through house login (map-only when the "
                             "card has no account)")
    args = parser.parse_args(argv)
    if args.live:
        return execute_live()
    if not args.plan:
        print("canary: say --plan (dry run) or --live (real run).",
              file=sys.stderr)
        return 3
    now = datetime.now(timezone.utc)
    entries = plan_run(load_cards(), load_state(), now.date(),
                       lease_held(LEASE_FILE))
    report, _lines = build_report(
        entries, now.isoformat(timespec="seconds"))
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
