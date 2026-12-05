"""Tests for the live half of canary.py: run_live with fakes only.
Nothing here probes, signs in, or touches the real book. Run from
scripts/housenode:
    python3 -m unittest tests.test_canary tests.test_canary_live -v
(test_canary.MainTests.test_live_refuses_with_exit_3 predates live
mode and would start a real run now: deselect it.)
"""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import canary  # noqa: E402

MONDAY = date(2026, 11, 9)
TUESDAY = date(2026, 11, 10)
AT = "2026-11-09T12:30:45+00:00"
BLOCK = {"url_contains": "x.com/account", "markers": ["Sign Out"]}
WITH_ACCOUNT = {"site": "a.com", "account_user": "james", "signed_in": BLOCK}
NO_ACCOUNT = {"site": "b.com", "signed_in": BLOCK}
SEWAGE_ACCT = {"site": "cubicutilitybilling.com", "account_user": "james"}
SEWAGE_NONE = {"site": "s.com"}


class Fakes:
    def __init__(self, probe=None, login=None, map_=None,
                 probe_exc=None, login_exc=None):
        self.calls = []
        self.saved = []
        self.journal = []
        self._probe = probe or {"state": "signed_out"}
        self._login = login or {"outcome": "signed_in", "submitted": True,
                                "run_id": "L1", "reason": "ok"}
        self._map = map_ or {"outcome": "mapped", "run_id": "M1",
                             "reason": "mapped"}
        self._probe_exc, self._login_exc = probe_exc, login_exc

    def probe(self, host, card):
        self.calls.append(("probe", host))
        if self._probe_exc:
            raise self._probe_exc
        return self._probe

    def login(self, host, card):
        self.calls.append(("login", host))
        if self._login_exc:
            raise self._login_exc
        return self._login

    def map(self, host, card):
        self.calls.append(("map", host))
        return self._map

    def save(self, host, entry):
        self.calls.append(("save", host))
        self.saved.append((host, entry))

    def n(self, kind):
        return sum(1 for c in self.calls if c[0] == kind)

    def run(self, cards, state=None, on_date=MONDAY, held=False):
        return canary.run_live(
            cards, state or {}, on_date, held, probe_fn=self.probe,
            login_fn=self.login, map_fn=self.map, save_fn=self.save,
            journal_fn=self.journal.append, at_iso=AT)


class LiveTests(unittest.TestCase):
    def test_lease_held_skips_everything(self):
        f = Fakes()
        s = f.run({"a.com": WITH_ACCOUNT, "s.com": SEWAGE_NONE}, held=True)
        self.assertEqual(s["counts"]["skipped"], 2)
        for kind in ("probe", "login", "map", "save"):
            self.assertEqual(f.n(kind), 0)
        self.assertEqual(len(f.journal), 2)
        for e in s["entries"]:
            self.assertEqual(e["reason"], "lease held")
            self.assertIsNone(e["branch"])
            self.assertIsNone(e["probe_result"])

    def test_probe_signed_in(self):
        f = Fakes(probe={"state": "signed_in", "signals": {"url": True}})
        s = f.run({"a.com": WITH_ACCOUNT})
        e = s["entries"][0]
        self.assertEqual((e["outcome"], e["branch"]),
                         ("signed_in", "probe_only"))
        self.assertEqual(f.n("login"), 0)
        self.assertEqual(f.n("map"), 0)
        host, entry = f.saved[0]
        self.assertEqual(entry["signed_in_first_seen"], AT)
        self.assertEqual(entry["status"], "signed_in")
        self.assertEqual(entry["signals"], {"url": True})

    def test_signed_out_account_logs_in_once(self):
        f = Fakes()
        s = f.run({"a.com": WITH_ACCOUNT})
        e = s["entries"][0]
        self.assertEqual(f.n("login"), 1)
        self.assertEqual(f.n("map"), 0)
        self.assertEqual(e["outcome"], "signed_in_after_login")
        self.assertEqual(e["branch"], "login")
        self.assertEqual(e["login_run_id"], "L1")

    def test_save_before_login_and_no_hint_mirror(self):
        f = Fakes()
        f.run({"a.com": WITH_ACCOUNT},
              state={"a.com": {"status": "signed_in",
                               "last_probe_result": "signed_in"}})
        kinds = [c[0] for c in f.calls]
        self.assertLess(kinds.index("save"), kinds.index("login"))
        entry = f.saved[0][1]
        self.assertEqual(entry["status"], "signed_in")  # not demoted
        self.assertNotIn("demotions", entry)
        self.assertEqual(entry["expiry_first_seen"], AT)

    def test_signed_out_mirrors_demotion_when_no_login(self):
        f = Fakes()
        f.run({"b.com": NO_ACCOUNT},
              state={"b.com": {"status": "signed_in", "demotions": 1}})
        entry = f.saved[0][1]
        self.assertEqual(entry["status"], "stale")
        self.assertEqual(entry["demotions"], 2)
        self.assertEqual(entry["at"], AT)

    def test_login_unconfirmed_is_stopped(self):
        f = Fakes(login={"outcome": "submitted_unconfirmed",
                         "reason": "pressed submit; not confirmed",
                         "run_id": "L2"})
        e = f.run({"a.com": WITH_ACCOUNT})["entries"][0]
        self.assertEqual(f.n("login"), 1)
        self.assertEqual(e["outcome"], "stopped")
        self.assertEqual(e["reason"], "pressed submit; not confirmed")

    def test_login_signed_in_without_submit(self):
        f = Fakes(login={"outcome": "signed_in", "run_id": "L3"})
        e = f.run({"a.com": WITH_ACCOUNT})["entries"][0]
        self.assertEqual(e["outcome"], "signed_in")

    def test_login_lease_busy_is_skipped(self):
        f = Fakes(login={"outcome": "lease_busy", "reason": "in use",
                         "run_id": "L4"})
        e = f.run({"a.com": WITH_ACCOUNT})["entries"][0]
        self.assertEqual((e["outcome"], e["reason"]), ("skipped", "in use"))

    def test_probe_timed_out_and_unknown(self):
        for state, text in (("timed_out", "probe timed_out"),
                            ("weird", "probe unknown")):
            f = Fakes(probe={"state": state})
            e = f.run({"a.com": WITH_ACCOUNT,
                       "b.com": NO_ACCOUNT})["entries"][0]
            self.assertEqual((e["outcome"], e["reason"]), ("stopped", text))
            self.assertEqual(f.n("login"), 0)
            self.assertEqual(f.n("map"), 0)

    def test_signed_out_without_account_maps(self):
        f = Fakes()
        e = f.run({"b.com": NO_ACCOUNT})["entries"][0]
        self.assertEqual(f.n("map"), 1)
        self.assertEqual(f.n("login"), 0)
        self.assertEqual((e["outcome"], e["branch"]),
                         ("mapped", "map_only"))

    def test_sewage_with_account(self):
        f = Fakes()
        e = f.run({"cubicutilitybilling.com": SEWAGE_ACCT})["entries"][0]
        self.assertEqual(f.n("probe"), 0)
        self.assertEqual(f.n("login"), 1)
        self.assertEqual(e["probe_result"], "signed_out")
        self.assertTrue(e["expected_permanent"])
        self.assertEqual(f.saved[0][1]["last_probe_result"], "signed_out")

    def test_sewage_without_account(self):
        f = Fakes()
        e = f.run({"s.com": SEWAGE_NONE})["entries"][0]
        self.assertEqual(f.n("probe"), 0)
        self.assertEqual(f.n("map"), 1)
        self.assertEqual(e["outcome"], "mapped")
        self.assertTrue(e["expected_permanent"])

    def test_weekly_site_tuesday_vs_monday(self):
        cards = {"fssabenefits.in.gov": WITH_ACCOUNT}
        self.assertEqual(Fakes().run(cards, on_date=TUESDAY)["total"], 0)
        self.assertEqual(Fakes().run(cards, on_date=MONDAY)["total"], 1)

    def test_exceptions_are_contained(self):
        f = Fakes(probe_exc=RuntimeError("boom"))
        s = f.run({"a.com": WITH_ACCOUNT, "b.com": NO_ACCOUNT})
        self.assertEqual(s["total"], 2)
        self.assertEqual(s["entries"][0]["outcome"], "stopped")
        self.assertEqual(s["entries"][0]["reason"], "boom")
        self.assertEqual(s["entries"][0]["probe_result"], "unknown")
        self.assertEqual(len(f.journal), 2)
        f = Fakes(login_exc=RuntimeError("bad login"))
        e = f.run({"a.com": WITH_ACCOUNT})["entries"][0]
        self.assertEqual((e["outcome"], e["reason"]),
                         ("stopped", "bad login"))

    def test_summary_and_journal_envelope(self):
        f = Fakes()
        s = f.run({"a.com": WITH_ACCOUNT, "b.com": NO_ACCOUNT,
                   "s.com": SEWAGE_NONE})
        self.assertEqual(s["total"], 3)
        self.assertEqual(sum(s["counts"].values()), 3)
        self.assertEqual(s["counts"]["signed_in_after_login"], 1)
        self.assertEqual(s["counts"]["mapped"], 2)
        self.assertEqual((s["house"], s["command"], s["mode"], s["at"]),
                         (1, "canary", "live", AT))
        self.assertEqual(len(f.journal), 3)
        for rec in f.journal:
            for key in ("house", "command", "run_id", "ts", "agent",
                        "site", "ok", "outcome", "reason", "branch",
                        "probe_result", "expected_permanent",
                        "login_run_id", "elapsed_ms"):
                self.assertIn(key, rec)
            self.assertEqual(rec["run_id"], f"20261109-123045-{rec['site']}")
            self.assertEqual(rec["agent"], "canary")
            self.assertEqual(rec["ok"], rec["outcome"] in (
                "signed_in", "signed_in_after_login", "mapped"))


if __name__ == "__main__":
    unittest.main()
