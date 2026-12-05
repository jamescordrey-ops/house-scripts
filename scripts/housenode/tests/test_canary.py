"""Tests for canary.py: synthetic cards and state only, never the
live book. Run from scripts/housenode:
    python3 -m unittest tests.test_canary tests.test_retirement -v
"""
import fcntl
import os
import sys
import tempfile
import unittest
from unittest import mock
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import canary  # noqa: E402

MONDAY = date(2026, 11, 9)
TUESDAY = date(2026, 11, 10)
SIGNED_IN_CARD = {"site": "xfinity.com",
                  "signed_in": {"url_contains": "xfinity.com/account",
                                "markers": ["Sign Out"]}}
NO_BLOCK_CARD = {"site": "sewage.example.com", "name": "Sewage"}


class CadenceTests(unittest.TestCase):
    def test_card_override_wins_both_ways(self):
        self.assertEqual(canary.classify_cadence(
            "xfinity.com", {"canary_cadence": "weekly"}), "weekly")
        self.assertEqual(canary.classify_cadence(
            "fssabenefits.in.gov", {"canary_cadence": "daily"}), "daily")

    def test_bad_override_is_ignored(self):
        self.assertEqual(canary.classify_cadence(
            "xfinity.com", {"canary_cadence": "hourly"}), "daily")

    def test_bank_and_fssa_default_weekly(self):
        self.assertEqual(canary.classify_cadence(
            "fssabenefits.in.gov", {}), "weekly")
        self.assertEqual(canary.classify_cadence(
            "example-bank.com", {"family": "bank"}), "weekly")
        self.assertEqual(canary.classify_cadence(
            "nwb.example.com", {"name": "Northwest Bank"}), "weekly")

    def test_ordinary_site_daily(self):
        self.assertEqual(canary.classify_cadence(
            "xfinity.com", SIGNED_IN_CARD), "daily")
        self.assertEqual(canary.classify_cadence("x.com", None), "daily")


class DueTodayTests(unittest.TestCase):
    def test_daily_always_due(self):
        for day in (MONDAY, TUESDAY, date(2026, 11, 15)):
            self.assertTrue(canary.due_today("xfinity.com", {}, day))

    def test_weekly_only_monday(self):
        self.assertTrue(canary.due_today("fssabenefits.in.gov", {}, MONDAY))
        self.assertFalse(
            canary.due_today("fssabenefits.in.gov", {}, TUESDAY))
        self.assertTrue(canary.due_today(
            "fssabenefits.in.gov", {}, "2026-11-09"))


class ProbeResultTests(unittest.TestCase):
    T1, T2, T3 = ("2026-11-09T06:40:00+00:00", "2026-11-10T06:40:00+00:00",
                  "2026-11-11T06:40:00+00:00")

    def test_first_signed_in_sets_first_seen(self):
        state = canary.apply_probe_result({}, "h", "signed_in", self.T1)
        entry = state["h"]
        self.assertEqual(entry["signed_in_first_seen"], self.T1)
        self.assertIsNone(entry["expiry_first_seen"])
        self.assertEqual(entry["last_probe_at"], self.T1)
        self.assertEqual(entry["last_probe_result"], "signed_in")
        self.assertIsNone(canary.session_lifetime_s(state, "h"))

    def test_signed_in_then_out_sets_expiry_and_lifetime(self):
        state = canary.apply_probe_result({}, "h", "signed_in", self.T1)
        state = canary.apply_probe_result(state, "h", "signed_out", self.T2)
        self.assertEqual(state["h"]["signed_in_first_seen"], self.T1)
        self.assertEqual(state["h"]["expiry_first_seen"], self.T2)
        self.assertEqual(canary.session_lifetime_s(state, "h"), 86400)

    def test_repeat_signed_in_keeps_first_seen(self):
        state = canary.apply_probe_result({}, "h", "signed_in", self.T1)
        state = canary.apply_probe_result(state, "h", "signed_in", self.T2)
        self.assertEqual(state["h"]["signed_in_first_seen"], self.T1)
        self.assertEqual(state["h"]["last_probe_at"], self.T2)

    def test_new_session_after_expiry_resets(self):
        state = canary.apply_probe_result({}, "h", "signed_in", self.T1)
        state = canary.apply_probe_result(state, "h", "signed_out", self.T2)
        state = canary.apply_probe_result(state, "h", "signed_in", self.T3)
        self.assertEqual(state["h"]["signed_in_first_seen"], self.T3)
        self.assertIsNone(state["h"]["expiry_first_seen"])

    def test_signed_out_without_prior_signed_in_sets_nothing(self):
        state = canary.apply_probe_result({}, "h", "signed_out", self.T1)
        self.assertNotIn("expiry_first_seen", state["h"])

    def test_timed_out_does_not_disturb_aging(self):
        state = canary.apply_probe_result({}, "h", "signed_in", self.T1)
        state = canary.apply_probe_result(state, "h", "timed_out", self.T2)
        self.assertEqual(state["h"]["signed_in_first_seen"], self.T1)
        self.assertIsNone(state["h"]["expiry_first_seen"])

    def test_existing_keys_kept_and_input_not_mutated(self):
        before = {"h": {"status": "signed_in", "at": "x",
                        "signals": {"url": True}, "demotions": 2},
                  "other": {"status": "signed_out"}}
        state = canary.apply_probe_result(before, "h", "signed_in", self.T1)
        for key in ("status", "at", "signals", "demotions"):
            self.assertEqual(state["h"][key], before["h"][key])
        self.assertEqual(state["other"], {"status": "signed_out"})
        self.assertNotIn("last_probe_at", before["h"])

    def test_bad_result_rejected(self):
        with self.assertRaises(ValueError):
            canary.apply_probe_result({}, "h", "maybe", self.T1)


class BranchTests(unittest.TestCase):
    def test_signed_in_is_probe_only(self):
        self.assertEqual(
            canary.decide_branch(SIGNED_IN_CARD, "signed_in"),
            {"branch": "probe_only", "expected_permanent": False})

    def test_not_signed_in_is_map_only(self):
        for result in ("signed_out", "timed_out", "unknown"):
            self.assertEqual(
                canary.decide_branch(SIGNED_IN_CARD, result),
                {"branch": "map_only", "expected_permanent": False})

    def test_no_signed_in_block_is_permanent_map_only(self):
        for result in ("signed_in", "signed_out", "timed_out", "unknown"):
            self.assertEqual(
                canary.decide_branch(NO_BLOCK_CARD, result),
                {"branch": "map_only", "expected_permanent": True})


class DriftTests(unittest.TestCase):
    def test_changed_added_removed(self):
        drift = canary.compare_offsets(
            {"row_1": 40, "row_2": 80, "gone": 5},
            {"row_1": 40, "row_2": 96, "new": 7})
        self.assertEqual(drift, [
            {"field": "gone", "was": 5, "now": None},
            {"field": "new", "was": None, "now": 7},
            {"field": "row_2", "was": 80, "now": 96}])

    def test_no_change_no_drift(self):
        self.assertEqual(canary.compare_offsets({"a": 1}, {"a": 1}), [])


class ReportTests(unittest.TestCase):
    def test_permanent_map_only_is_not_a_problem(self):
        entries = [{"host": "sewage", "branch": "map_only",
                    "expected_permanent": True, "probe_result": "unknown",
                    "drift": [], "skipped": False, "skip_reason": None}]
        report, lines = canary.build_report(entries, "t")
        self.assertEqual(report["needs_attention"], 0)
        self.assertEqual(report["entries"][0]["status"], "ok")
        self.assertTrue(any("expected" in line for line in lines))

    def test_drift_and_lost_session_need_attention(self):
        entries = [
            {"host": "a", "branch": "map_only", "probe_result": "signed_out",
             "drift": [{"field": "row_2", "was": 80, "now": 96}],
             "skipped": False},
            {"host": "b", "branch": "map_only", "probe_result": "signed_out",
             "drift": [], "skipped": False},
            {"host": "c", "branch": "probe_only",
             "probe_result": "signed_in", "drift": [], "skipped": False}]
        report, _ = canary.build_report(entries, "t")
        self.assertEqual(report["counts"], {
            "ok": 1, "skipped": 0, "drift": 1, "no_session": 1})
        self.assertEqual(report["needs_attention"], 2)

    def test_skips_are_not_failures(self):
        entries = [{"host": "a", "branch": None, "probe_result": None,
                    "drift": [], "skipped": True,
                    "skip_reason": "lease held"}]
        report, lines = canary.build_report(entries, "t")
        self.assertEqual(report["needs_attention"], 0)
        self.assertEqual(report["counts"]["skipped"], 1)
        self.assertIn("skipped (lease held)", lines[1])


class PlanRunTests(unittest.TestCase):
    CARDS = {"xfinity.com": SIGNED_IN_CARD,
             "sewage.example.com": NO_BLOCK_CARD,
             "fssabenefits.in.gov": {"site": "fssabenefits.in.gov"}}

    def test_lease_held_skips_everything_due(self):
        entries = canary.plan_run(self.CARDS, {}, MONDAY, True)
        self.assertEqual(len(entries), 3)
        for entry in entries:
            self.assertTrue(entry["skipped"])
            self.assertEqual(entry["skip_reason"], "lease held")
        report, _ = canary.build_report(entries, "t")
        self.assertEqual(report["needs_attention"], 0)
        self.assertEqual(report["counts"]["skipped"], 3)

    def test_weekly_site_absent_on_tuesday(self):
        hosts = [e["host"] for e in
                 canary.plan_run(self.CARDS, {}, TUESDAY, True)]
        self.assertEqual(hosts, ["sewage.example.com", "xfinity.com"])

    def test_branch_from_last_probe_result(self):
        state = {"xfinity.com": {"last_probe_result": "signed_in"}}
        by_host = {e["host"]: e for e in
                   canary.plan_run(self.CARDS, state, MONDAY, False)}
        self.assertEqual(by_host["xfinity.com"]["branch"], "probe_only")
        self.assertEqual(by_host["fssabenefits.in.gov"]["branch"],
                         "map_only")
        self.assertEqual(by_host["fssabenefits.in.gov"]["probe_result"],
                         "unknown")
        self.assertTrue(by_host["sewage.example.com"]["expected_permanent"])
        self.assertFalse(any(e["skipped"] for e in by_host.values()))


class LeaseHeldTests(unittest.TestCase):
    def test_missing_and_free_and_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "desktop.lease"
            self.assertFalse(canary.lease_held(path))
            path.write_text("")
            self.assertFalse(canary.lease_held(path))
            fd = os.open(path, os.O_RDWR)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.assertTrue(canary.lease_held(path))
            finally:
                os.close(fd)
            self.assertFalse(canary.lease_held(path))

    def test_never_acquires(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "desktop.lease"
            path.write_text("")
            canary.lease_held(path)
            fd = os.open(path, os.O_RDWR)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # no raise
            finally:
                os.close(fd)


class MainTests(unittest.TestCase):
    def test_live_dispatches_to_execute_live(self):
        # --live is a real run since the live executor landed; the
        # dispatch is what is tested here, with the run itself mocked
        # out so the suite never touches the real book or desktop.
        with mock.patch.object(canary, "execute_live",
                               return_value=0) as run:
            self.assertEqual(canary.main(["--live"]), 0)
            run.assert_called_once_with()

    def test_no_flag_is_usage_error(self):
        self.assertEqual(canary.main([]), 3)


if __name__ == "__main__":
    unittest.main()
