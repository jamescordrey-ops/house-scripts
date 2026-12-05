"""Offline approval-ticket tests; all state lives in temporary stores."""

import copy
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tickets


class AmountTests(unittest.TestCase):
    def test_parse_and_format(self):
        for text, cents in (("57", 5700), ("57.0", 5700), ("57.00", 5700),
                            ("$57.00", 5700), ("1,234.56", 123456),
                            ("$1,234.56", 123456), ("0", 0), ("0.01", 1),
                            ("12.3", 1230), ("1,234,567.89", 123456789)):
            with self.subTest(text=text):
                self.assertEqual(tickets.parse_amount(text), cents)
                self.assertEqual(tickets.parse_amount(tickets.format_amount(cents)),
                                 cents)
        self.assertEqual(tickets.format_amount(5700), "57.00")
        self.assertEqual(tickets.format_amount(1), "0.01")
        self.assertEqual(tickets.format_amount(123456), "1234.56")

    def test_parse_rejections(self):
        for value in (57.0, 57, True, None, b"57", "", " 57", "57 ", "57\n",
                      "-57", "$-57.00", "+57", ".50", "57.", "57.000",
                      "1,23.45", "1234,567.89", "1,,234", "1e2", "NaN",
                      "$$57", "57 dollars", "５７", "1_234.56"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    tickets.parse_amount(value)

    def test_format_rejections(self):
        for value in (-1, 57.0, "57", True, None):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    tickets.format_amount(value)


class TicketTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = Path(temporary.name)
        self.now = datetime(2026, 11, 9, 12, 0, tzinfo=timezone.utc)
        self.host = "bills.example.com"

    def create(self, **kwargs):
        values = {"host": self.host, "amount_cents": 5700,
                  "yes_text": "Yes, pay $57.00.\nJames", "now": self.now,
                  "store_dir": self.store}
        values.update(kwargs)
        return tickets.create_ticket(**values)

    def load(self, ticket):
        return tickets.load_ticket(ticket["id"], store_dir=self.store)

    def pay(self, ticket, amount=5700, commit=None, **kwargs):
        return tickets.guarded_pay(
            ticket["id"], self.host, lambda: amount,
            commit if commit is not None else Mock(), now=self.now,
            store_dir=self.store, **kwargs)

    def test_create_fields_and_expiry(self):
        ticket = self.create(host="  BILLS.Example.COM  ")
        self.assertRegex(ticket["id"], r"^tkt_[0-9a-f]{12}$")
        self.assertEqual(ticket, {
            "id": ticket["id"], "host": self.host, "amount_cents": 5700,
            "yes_text": "Yes, pay $57.00.\nJames",
            "yes_at": self.now.isoformat(), "created_at": self.now.isoformat(),
            "expires_at": (self.now + timedelta(seconds=3600)).isoformat(),
            "created_by": "five", "status": "open", "spent_at": None,
            "spent_note": None,
        })
        self.assertIs(type(ticket["amount_cents"]), int)
        self.assertEqual(tickets.EXPIRY_S, 3600)
        self.assertEqual(self.load(ticket), ticket)
        self.assertEqual(list(self.store.iterdir()),
                         [self.store / (ticket["id"] + ".json")])
        self.assertEqual(self.create(created_by="james")["created_by"], "james")

    def test_store_selection_and_sorted_list(self):
        later = self.create(now=self.now + timedelta(seconds=10))
        earlier = self.create()
        with patch.dict("os.environ", {"HOUSE_TICKETS_DIR": str(self.store)}):
            self.assertEqual(tickets.load_ticket(later["id"]), later)
            self.assertEqual(tickets.list_tickets(), [earlier, later])
            env_ticket = tickets.create_ticket(self.host, 1, "yes", now=self.now)
            self.assertEqual(self.load(env_ticket), env_ticket)
            with tempfile.TemporaryDirectory(dir=self.store) as other:
                self.assertIsNone(tickets.load_ticket(later["id"], store_dir=other))
        self.assertEqual(tickets.list_tickets(store_dir=self.store / "missing"), [])
        with patch.object(tickets.Path, "home", return_value=self.store):
            with patch.dict("os.environ", {}, clear=True):
                default_ticket = tickets.create_ticket(self.host, 1, "yes",
                                                       now=self.now)
                path = self.store / ".local/share/house/tickets"
                self.assertEqual(tickets.load_ticket(default_ticket["id"],
                                                     store_dir=path), default_ticket)

    def test_load_missing_and_unreadable(self):
        self.assertIsNone(tickets.load_ticket("tkt_000000000000", self.store))
        ticket = self.create()
        path = self.store / (ticket["id"] + ".json")
        for contents in (b"not json", b"\xff", b"[]"):
            path.write_bytes(contents)
            self.assertIsNone(self.load(ticket))
            self.assertEqual(tickets.list_tickets(self.store), [])
        with patch.object(Path, "read_text", side_effect=PermissionError):
            self.assertIsNone(self.load(ticket))

    def test_check_refusals_and_exact_pass(self):
        ticket = self.create()
        expiry = self.now + timedelta(seconds=3600)
        self.assertIsNone(tickets.check_ticket(ticket, self.host, 5700,
                                               now=expiry - timedelta(seconds=1)))
        self.assertIsNone(tickets.check_ticket(ticket, self.host.upper(), 5700,
                                               now=self.now))
        cases = [
            (None, self.host, 5700, self.now, "no ticket"),
            (ticket, self.host, 5700, expiry, "ticket expired"),
            (ticket, "other.example.com", 5699, self.now,
             "wrong biller: ticket is for bills.example.com, page is other.example.com"),
            (ticket, self.host, 5699, self.now,
             "amount differs: ticket is $57.00, page reads $56.99"),
            (ticket, self.host, 5701, self.now,
             "amount differs: ticket is $57.00, page reads $57.01"),
            (dict(ticket, status="spent"), "wrong", 0, expiry, "ticket already spent"),
            (ticket, "wrong", 0, expiry, "ticket expired"),
        ]
        original = copy.deepcopy(ticket)
        stored = (self.store / (ticket["id"] + ".json")).read_bytes()
        for candidate, host, amount, now, reason in cases:
            with self.subTest(reason=reason):
                before = copy.deepcopy(candidate)
                self.assertEqual(tickets.check_ticket(candidate, host, amount, now),
                                 reason)
                self.assertEqual(candidate, before)
                self.assertEqual(self.load(ticket), original)
                self.assertEqual((self.store / (ticket["id"] + ".json")).read_bytes(),
                                 stored)

    def test_spend_once(self):
        ticket = self.create()
        spent_at = self.now + timedelta(seconds=10)
        spent = tickets.spend_ticket(ticket["id"], note="paid", now=spent_at,
                                     store_dir=self.store)
        self.assertEqual(spent, dict(ticket, status="spent",
                                    spent_at=spent_at.isoformat(), spent_note="paid"))
        self.assertEqual(self.load(ticket), spent)
        with self.assertRaises(tickets.Refused) as refused:
            tickets.spend_ticket(ticket["id"], now=self.now, store_dir=self.store)
        self.assertEqual(refused.exception.reason, "ticket already spent")
        self.assertEqual(str(refused.exception), "ticket already spent")
        self.assertEqual(self.load(ticket), spent)

    def test_spend_expired_or_missing(self):
        ticket = self.create()
        with self.assertRaisesRegex(tickets.Refused, "ticket expired"):
            tickets.spend_ticket(ticket["id"], now=self.now + timedelta(seconds=3600),
                                 store_dir=self.store)
        self.assertEqual(self.load(ticket), ticket)
        with self.assertRaisesRegex(tickets.Refused, "no ticket"):
            tickets.spend_ticket("tkt_000000000000", now=self.now, store_dir=self.store)

    def test_guarded_pay_mismatch(self):
        ticket = self.create()
        commit = Mock()
        self.assertEqual(self.pay(ticket, amount=5701, commit=commit), {
            "ok": False, "refused": "amount differs: ticket is $57.00, page reads $57.01",
            "ticket_spent": False,
        })
        commit.assert_not_called()
        self.assertEqual(self.load(ticket), ticket)

    def test_guarded_pay_spends_before_commit_and_never_repeats(self):
        ticket = self.create()

        def click():
            self.assertEqual(self.load(ticket)["status"], "spent")

        commit = Mock(side_effect=click)
        read_amount = Mock(return_value=5700)
        result = tickets.guarded_pay(ticket["id"], self.host, read_amount, commit,
                                     now=self.now, store_dir=self.store)
        self.assertEqual(result, {"ok": True, "ticket_spent": True, "amount_cents": 5700})
        read_amount.assert_called_once_with()
        commit.assert_called_once_with()
        self.assertEqual(self.pay(ticket, commit=commit), {
            "ok": False, "refused": "ticket already spent", "ticket_spent": False,
        })
        commit.assert_called_once_with()

    def test_guarded_pay_dry_run(self):
        ticket = self.create()
        commit = Mock()
        with patch.object(tickets, "spend_ticket") as spend:
            self.assertEqual(self.pay(ticket, commit=commit, dry_run=True), {
                "ok": True, "dry_run": True, "ticket_spent": False,
            })
        spend.assert_not_called()
        commit.assert_not_called()
        self.assertEqual(self.load(ticket), ticket)

    def test_guarded_pay_refusing_gate_leaves_ticket_open(self):
        ticket = self.create()
        commit = Mock()
        gate = Mock(return_value="gate says no")
        self.assertEqual(self.pay(ticket, commit=commit, gate=gate), {
            "ok": False, "refused": "gate says no", "ticket_spent": False,
        })
        gate.assert_called_once_with(5700)
        commit.assert_not_called()
        self.assertEqual(self.load(ticket), ticket)

    def test_guarded_pay_refusing_gate_in_dry_run(self):
        ticket = self.create()
        commit = Mock()
        gate = Mock(return_value="gate says no")
        self.assertEqual(self.pay(ticket, commit=commit, gate=gate, dry_run=True), {
            "ok": False, "refused": "gate says no", "ticket_spent": False,
        })
        commit.assert_not_called()
        self.assertEqual(self.load(ticket), ticket)

    def test_guarded_pay_passing_gate_sees_open_ticket_then_spends_once(self):
        ticket = self.create()
        states = []
        gate = Mock(side_effect=lambda cents: states.append(self.load(ticket)["status"]))
        commit = Mock(side_effect=lambda: states.append(self.load(ticket)["status"]))
        self.assertEqual(self.pay(ticket, commit=commit, gate=gate), {
            "ok": True, "ticket_spent": True, "amount_cents": 5700,
        })
        gate.assert_called_once_with(5700)
        commit.assert_called_once_with()
        self.assertEqual(states, ["open", "spent"])
        self.assertEqual(self.load(ticket)["status"], "spent")

    def test_guarded_pay_commit_error_burns_ticket(self):
        ticket = self.create()
        commit = Mock(side_effect=RuntimeError("click failed"))
        self.assertEqual(self.pay(ticket, commit=commit), {
            "ok": False, "error": "click failed", "ticket_spent": True,
        })
        self.assertEqual(self.load(ticket)["status"], "spent")
        self.assertEqual(self.pay(ticket, commit=commit)["refused"], "ticket already spent")
        commit.assert_called_once_with()

    def test_concurrent_payments_commit_only_once(self):
        ticket = self.create()
        ready = threading.Barrier(2)
        commit = Mock()

        def read_amount():
            ready.wait(timeout=5)
            return 5700

        def pay():
            return tickets.guarded_pay(ticket["id"], self.host, read_amount, commit,
                                       now=self.now, store_dir=self.store)

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda _: pay(), range(2)))
        self.assertCountEqual(results, [
            {"ok": True, "ticket_spent": True, "amount_cents": 5700},
            {"ok": False, "refused": "ticket already spent", "ticket_spent": False},
        ])
        commit.assert_called_once_with()
        self.assertEqual(self.load(ticket)["status"], "spent")

    def test_gate_check(self):
        ticket = self.create()
        for url, amount, allow, reason in (
                ("https://bills.example.com/pay", None, False,
                 "amount not read from the page"),
                ("https://other.example.com/pay", 5700, False,
                 "wrong biller: ticket is for bills.example.com, page is other.example.com"),
                ("https://BILLS.example.com:443/pay?step=2", 5700, True, "ok")):
            with self.subTest(url=url, amount=amount):
                self.assertEqual(tickets.gate_check(ticket["id"], url, amount,
                                                    now=self.now, store_dir=self.store),
                                 {"allow": allow, "reason": reason, "ticket": ticket["id"]})
        self.assertEqual(tickets.gate_check(None, "https://bills.example.com", 5700,
                                            now=self.now, store_dir=self.store),
                         {"allow": False, "reason": "no ticket", "ticket": None})
        self.assertEqual(self.load(ticket), ticket)


if __name__ == "__main__":
    unittest.main()
