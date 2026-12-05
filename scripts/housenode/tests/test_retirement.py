"""Tests for retirement.py: synthetic state and journal records only."""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import retirement  # noqa: E402

JAMES, DANA = retirement.FSSA_ACCOUNTS
START = date(2026, 12, 1)


def signin(account, day, driver="site_login", wrong_pair=False):
    return {"kind": "sign_in", "account": account, "driver": driver,
            "wrong_pair": wrong_pair, "on": day.isoformat()}


def clean_records():
    return [signin(a, START + timedelta(days=d))
            for a in (JAMES, DANA) for d in (1, 10, 20)]


def counting():
    return retirement.start_clock(
        retirement.new_clock(), START, grading_passed=True)


class StartClockTests(unittest.TestCase):
    def test_refuses_without_grading_passed(self):
        for flag in (False, None, "yes", 1):
            with self.assertRaises(ValueError):
                retirement.start_clock(retirement.new_clock(), START, flag)

    def test_starts_counting(self):
        state = counting()
        self.assertEqual(state["started_on"], "2026-12-01")
        self.assertEqual(state["status"], "counting")

    def test_input_not_mutated(self):
        before = retirement.new_clock()
        retirement.start_clock(before, START, True)
        self.assertEqual(before["status"], "not_started")


class EvaluateTests(unittest.TestCase):
    def test_clean_reaches_ready_at_day_30(self):
        records = clean_records()
        day29 = retirement.evaluate(records, START + timedelta(days=29),
                                    counting())
        self.assertTrue(day29["clean_so_far"])
        self.assertFalse(day29["ready"])
        self.assertEqual(day29["days_elapsed"], 29)
        day30 = retirement.evaluate(records, START + timedelta(days=30),
                                    counting())
        self.assertTrue(day30["ready"])
        self.assertEqual(day30["days_elapsed"], 30)
        self.assertEqual(day30["days_required"], 30)
        self.assertEqual(day30["signins"], {JAMES: 3, DANA: 3})
        self.assertEqual(day30["misses"], [])

    def test_too_few_signins_is_not_clean_or_ready(self):
        records = clean_records()[:-1]  # Dana has 2
        verdict = retirement.evaluate(records, START + timedelta(days=40),
                                      counting())
        self.assertFalse(verdict["clean_so_far"])
        self.assertFalse(verdict["ready"])
        self.assertEqual(verdict["signins"][DANA], 2)

    def test_login_pick_signins_do_not_count(self):
        records = [signin(a, START + timedelta(days=d), driver="login_pick")
                   for a in (JAMES, DANA) for d in (1, 2, 3)]
        verdict = retirement.evaluate(records, START + timedelta(days=31),
                                      counting())
        self.assertEqual(verdict["signins"], {JAMES: 0, DANA: 0})
        self.assertFalse(verdict["ready"])

    def test_wrong_pair_is_a_miss(self):
        records = clean_records() + [
            signin(JAMES, START + timedelta(days=5), wrong_pair=True)]
        verdict = retirement.evaluate(records, START + timedelta(days=31),
                                      counting())
        self.assertFalse(verdict["clean_so_far"])
        self.assertFalse(verdict["ready"])
        self.assertEqual(len(verdict["misses"]), 1)
        self.assertIn("wrong-account pair", verdict["misses"][0])

    def test_fallback_is_a_miss(self):
        records = clean_records() + [
            {"kind": "fallback", "driver": "login_pick",
             "on": (START + timedelta(days=7)).isoformat()}]
        verdict = retirement.evaluate(records, START + timedelta(days=31),
                                      counting())
        self.assertFalse(verdict["ready"])
        self.assertIn("fallback to login_pick", verdict["misses"][0])

    def test_red_fssa_canary_is_a_miss_green_is_not(self):
        green = {"kind": "canary", "site": "fssa", "green": True,
                 "on": "2026-12-03"}
        red = {"kind": "canary", "site": "fssa", "green": False,
               "on": "2026-12-04"}
        other = {"kind": "canary", "site": "xfinity", "green": False,
                 "on": "2026-12-04"}
        now = START + timedelta(days=31)
        self.assertTrue(retirement.evaluate(
            clean_records() + [green, other], now, counting())["ready"])
        verdict = retirement.evaluate(
            clean_records() + [green, red], now, counting())
        self.assertFalse(verdict["ready"])
        self.assertEqual(len(verdict["misses"]), 1)

    def test_records_before_start_are_ignored(self):
        old_fallback = {"kind": "fallback", "driver": "login_pick",
                        "on": "2026-11-20"}
        verdict = retirement.evaluate(
            clean_records() + [old_fallback], START + timedelta(days=30),
            counting())
        self.assertEqual(verdict["misses"], [])
        self.assertTrue(verdict["ready"])

    def test_not_started_is_never_ready(self):
        verdict = retirement.evaluate(
            clean_records(), START + timedelta(days=90),
            retirement.new_clock())
        self.assertFalse(verdict["ready"])
        self.assertEqual(verdict["days_elapsed"], 0)


class RecordMissTests(unittest.TestCase):
    def test_restarts_the_clock_and_keeps_the_miss(self):
        state = counting()
        miss_day = START + timedelta(days=12)
        state = retirement.record_miss(state, miss_day, "fallback used")
        self.assertEqual(state["started_on"], miss_day.isoformat())
        self.assertEqual(state["status"], "counting")
        self.assertEqual(state["misses"],
                         [{"on": miss_day.isoformat(),
                           "reason": "fallback used"}])

    def test_restart_forgets_earlier_records_and_needs_30_more(self):
        miss_day = START + timedelta(days=12)
        state = retirement.record_miss(counting(), miss_day, "wrong pair")
        records = clean_records() + [
            signin(JAMES, START + timedelta(days=11), wrong_pair=True)]
        # Old wrong_pair predates the restart, but so do the sign-ins.
        verdict = retirement.evaluate(
            records, START + timedelta(days=30), state)
        self.assertEqual(verdict["misses"], [])
        self.assertEqual(verdict["days_elapsed"], 18)
        self.assertFalse(verdict["ready"])

    def test_miss_before_start_does_not_start_clock(self):
        state = retirement.record_miss(
            retirement.new_clock(), START, "early")
        self.assertIsNone(state["started_on"])
        self.assertEqual(state["status"], "not_started")
        self.assertEqual(len(state["misses"]), 1)


if __name__ == "__main__":
    unittest.main()
