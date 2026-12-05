#!/usr/bin/python3
"""Offline tests for Phase 7 part 2: the shipped cards, the card sync, and
the Shield/desktop tools of house_tools.

Run with plain python3 (no pytest):  python3 tests/test_phase7.py

Nothing here can reach the Shield, the ThinkCentre, or Chrome. Before the
tools are imported, HOUSE_HOME points at a temp folder, and every way house_tools
could start a process or open a connection (subprocess, os.system, sockets)
is replaced by a function that fails the test. Only dry_run paths and refusals
are exercised, so a green run means no real contact was attempted.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
CARDS_ROOT = SRC / "book-cards"
REQUIRED = ("name", "surface", "summary", "entry", "steps", "verify",
            "quirks", "notes")
LIST_FIELDS = ("steps", "quirks", "notes")
EXPECTED = {
    "shield": ["fetcher", "fire", "pick-routing", "playlist", "search",
               "verify"],
    "desktop": ["apps"],
}

# A throwaway HOUSE_HOME, set before house / house_tools are imported, so
# BOOK_DIR can never be the live book.
TMP = tempfile.TemporaryDirectory(prefix="phase7-test-")
os.environ["HOUSE_HOME"] = str(Path(TMP.name) / "house-home")
os.environ.pop("HOUSE_LIVE", None)
sys.path.insert(0, str(SRC))

import yaml  # noqa: E402
import house  # noqa: E402
import house_tools  # noqa: E402

_real_run = subprocess.run  # only used for `python3 house.py cards sync`


class Contact(AssertionError):
    """Raised if a test path tries to start a process or open a socket."""


def _blocked(*args, **kwargs):
    raise Contact(f"blocked real contact attempt: {args[:1]!r}")


def block_contact():
    for owner, name in ((subprocess, "run"), (subprocess, "Popen"),
                        (subprocess, "call"), (subprocess, "check_output"),
                        (subprocess, "check_call"), (os, "system"),
                        (os, "execv"), (os, "execvp"), (os, "posix_spawn"),
                        (socket.socket, "connect"),
                        (socket, "create_connection")):
        if hasattr(owner, name):
            setattr(owner, name, _blocked)


def all_cards():
    paths = sorted(CARDS_ROOT.glob("*/*.yaml"))
    assert paths, f"no cards found under {CARDS_ROOT}"
    return paths


def expect_tool_error(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except house_tools.ToolError as exc:
        return str(exc)
    raise AssertionError(f"expected ToolError from {fn.__name__}{args}")


def spec(name):
    return house_tools.REGISTRY[name]


# ---------------------------------------------------------------- cards

def test_cards_parse_and_have_required_fields():
    found = {}
    for path in all_cards():
        card = yaml.safe_load(path.read_text())
        assert isinstance(card, dict), f"{path}: not a mapping"
        for field in REQUIRED:
            assert field in card, f"{path}: missing {field}"
        for field in ("name", "surface", "summary", "entry", "verify"):
            assert isinstance(card[field], str) and card[field].strip(), (
                f"{path}: {field} must be non-empty text")
        for field in LIST_FIELDS:
            assert isinstance(card[field], list), f"{path}: {field} not a list"
        assert card["steps"] and card["quirks"], f"{path}: empty steps/quirks"
        assert all(isinstance(item, str) for item in card["steps"] +
                   card["quirks"]), f"{path}: steps and quirks are strings"
        assert card["notes"] == [], f"{path}: notes must start empty"
        assert card["surface"] == path.parent.name, (
            f"{path}: surface does not match its folder")
        found.setdefault(path.parent.name, []).append(path.stem)
    assert found == EXPECTED, f"card set is {found}, expected {EXPECTED}"
    print(f"PASS cards parse with all required fields ({len(all_cards())} cards)")


def test_cards_hold_no_secrets_or_urls_with_logins():
    for path in all_cards():
        text = path.read_text()
        for line in text.splitlines():
            if "://" in line:
                after = line.split("://", 1)[1]
                assert "@" not in after.split("/", 1)[0], (
                    f"{path}: URL with login part: {line.strip()}")
    print("PASS cards carry no URL-with-login text")


# --------------------------------------------------------- validate_args

def test_validate_args():
    shield_search = spec("shield_search")
    ok = house_tools.validate_args(
        shield_search, {"kind": "movie", "id": "tt0000001"})
    assert ok == {"kind": "movie", "id": "tt0000001"}, ok
    ok = house_tools.validate_args(
        shield_search, {"kind": "series", "id": "tt0000001:1:2",
                        "no_pick": True})
    assert ok["no_pick"] is True
    print("PASS validate_args: valid args pass")

    msg = expect_tool_error(house_tools.validate_args, shield_search,
                            {"kind": "movie", "id": 123})
    assert "id" in msg, msg
    msg = expect_tool_error(house_tools.validate_args, spec("shield_playlist"),
                            {"total": "three"})
    assert "total" in msg, msg
    msg = expect_tool_error(house_tools.validate_args, shield_search,
                            {"kind": "movie", "id": "tt1", "no_pick": "maybe"})
    assert "no_pick" in msg, msg
    print("PASS validate_args: wrong type rejected")

    msg = expect_tool_error(house_tools.validate_args, shield_search,
                            {"kind": "movie"})
    assert "id" in msg and "required" in msg.lower(), msg
    print("PASS validate_args: missing required rejected")

    msg = expect_tool_error(house_tools.validate_args, shield_search,
                            {"kind": "movie", "id": "tt1", "extra": 1})
    assert "extra" in msg, msg
    print("PASS validate_args: unknown arg rejected")

    msg = expect_tool_error(house_tools.validate_args, shield_search,
                            {"kind": "documentary", "id": "tt1"})
    assert "kind" in msg and "movie" in msg, msg
    msg = expect_tool_error(house_tools.validate_args, spec("shield_fire"),
                            {"player": "chromecast"})
    assert "player" in msg, msg
    print("PASS validate_args: enum violation rejected")


def test_dispatch_unknown_tool_errors():
    msg = expect_tool_error(house_tools.dispatch, "shield_launch_missiles", {})
    assert "shield_launch_missiles" in msg, msg
    print("PASS dispatch: unknown tool errors")


# ------------------------------------------------------ live-only refusal

def test_live_tools_refuse_without_confirm_and_env():
    for name, args in (("shield_fire", {}), ("shield_playlist", {"total": 3})):
        os.environ.pop("HOUSE_LIVE", None)
        verdict = house_tools.dispatch(name, dict(args))
        assert verdict["ok"] is False and verdict.get("refused") is True, (
            name, verdict)
        # confirm alone is not enough.
        verdict = house_tools.dispatch(name, {**args, "confirm": "FIRE"})
        assert verdict.get("refused") is True, (name, verdict)
        # HOUSE_LIVE alone is not enough, and the confirm must be exact.
        os.environ["HOUSE_LIVE"] = "1"
        try:
            verdict = house_tools.dispatch(name, dict(args))
            assert verdict.get("refused") is True, (name, verdict)
            verdict = house_tools.dispatch(name, {**args, "confirm": "fire"})
            assert verdict.get("refused") is True, (name, verdict)
        finally:
            os.environ.pop("HOUSE_LIVE", None)
        print(f"PASS {name} refuses without confirm=FIRE and HOUSE_LIVE=1")


# ----------------------------------------------------------- dry runs

def assert_dry_run(name, args):
    verdict = house_tools.dispatch(name, args, dry_run=True)
    assert verdict["ok"] is True and verdict["dry_run"] is True, verdict
    would = verdict["result"].get("would_run")
    assert would, f"{name}: dry run listed nothing: {verdict}"
    assert "returncode" not in verdict["result"], f"{name}: it executed"
    assert "stdout" not in verdict["result"], f"{name}: it executed"
    return would


def test_dry_runs_describe_and_execute_nothing():
    would = assert_dry_run("shield_search",
                           {"kind": "movie", "id": "tt0000001"})
    assert any("multi_search.py" in str(part) for part in would[0]), would
    assert "movie" in would[0] and "tt0000001" in would[0], would
    print("PASS dry_run shield_search returns would_run, executes nothing")

    # Even with both live gates open, dry_run must still execute nothing.
    os.environ["HOUSE_LIVE"] = "1"
    try:
        would = assert_dry_run("shield_playlist",
                               {"total": 3, "confirm": "FIRE"})
    finally:
        os.environ.pop("HOUSE_LIVE", None)
    assert len(would) >= 2, would
    print("PASS dry_run shield_playlist (confirm+env set) returns would_run, "
          "executes nothing")

    would = assert_dry_run("apps_open", {})
    assert any("open-trio.py" in str(part) for part in would[0]), would
    print("PASS dry_run apps_open returns would_run, executes nothing")

    would = assert_dry_run("shield_verify", {})
    assert any("media_session" in str(part) for part in would[0]), would
    print("PASS dry_run shield_verify returns would_run, executes nothing")


# --------------------------------------------------------- card loading

def test_sync_and_load_card_from_temp_book():
    book = Path(tempfile.mkdtemp(prefix="book-", dir=TMP.name))
    assert not (book / "shield").exists()
    lines = house.sync_cards(CARDS_ROOT, book)
    assert len(lines) == len(all_cards()), lines
    assert all(line.startswith("copied ") for line in lines), lines
    for kind, names in EXPECTED.items():
        for stem in names:
            assert (book / kind / f"{stem}.yaml").is_file(), (kind, stem)
    print(f"PASS sync_cards copies {len(lines)} cards into a temp book")

    card = house_tools.load_card("shield", "pick-routing", book)
    assert card["surface"] == "shield" and card["notes"] == [], card
    assert "40 Mbps" in json.dumps(card), card
    desktop = house_tools.load_card("desktop", "apps", book)
    assert desktop["name"] and "open-trio.py" in desktop["entry"], desktop
    print("PASS load_card loads synced shield and desktop cards")

    # A second sync is repeatable.
    assert house.sync_cards(CARDS_ROOT, book) == lines
    expect_tool_error(house_tools.load_card, "shield", "no-such-card", book)
    expect_tool_error(house_tools.load_card, "shield", "../sites/geico", book)
    print("PASS load_card refuses a missing card and a path escape")

    # card_get dry-run points at a path, still without executing anything.
    verdict = house_tools.dispatch(
        "card_get", {"kind": "shield", "name": "search"}, dry_run=True)
    assert verdict["ok"] and verdict["result"]["would_run"], verdict
    print("PASS card_get dry_run names the card path only")


def test_cards_sync_cli_uses_house_home_override():
    home = Path(tempfile.mkdtemp(prefix="home-", dir=TMP.name))
    env = {**os.environ, "HOUSE_HOME": str(home)}
    env.pop("HOUSE_LIVE", None)
    proc = _real_run([sys.executable, str(SRC / "house.py"), "cards", "sync"],
                     env=env, capture_output=True, text=True, timeout=60,
                     check=False)
    assert proc.returncode == 0, (proc.returncode, proc.stderr)
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("copied ")]
    assert len(lines) == len(all_cards()), proc.stdout
    assert (home / "book/shield/search.yaml").is_file()
    assert (home / "book/desktop/apps.yaml").is_file()
    print("PASS `house cards sync` copies into HOUSE_HOME/book "
          "(one line per card)")

    bad = _real_run([sys.executable, str(SRC / "house.py"), "cards", "sync",
                     "--source", str(home / "nope")], env=env,
                    capture_output=True, text=True, timeout=60, check=False)
    assert bad.returncode == 3 and "no card source" in bad.stderr, bad
    print("PASS `house cards sync` with a missing source exits 3")


def main() -> int:
    # The CLI test starts python3 once on purpose (via _real_run). It runs
    # first; after it, every way to start a process or open a socket is
    # blocked for all remaining tests.
    failures = 0
    order = [test_cards_sync_cli_uses_house_home_override, block_contact,
             test_cards_parse_and_have_required_fields,
             test_cards_hold_no_secrets_or_urls_with_logins,
             test_validate_args,
             test_dispatch_unknown_tool_errors,
             test_live_tools_refuse_without_confirm_and_env,
             test_dry_runs_describe_and_execute_nothing,
             test_sync_and_load_card_from_temp_book]
    for step in order:
        try:
            step()
        except AssertionError as exc:
            failures += 1
            print(f"FAIL {step.__name__}: {exc}")
    TMP.cleanup()
    print("ALL PASSED" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
