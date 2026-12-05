"""Offline tests for house pay's live amount reader; no browser is touched."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import house
import tickets


class FakePage:
    def __init__(self):
        self.closed = 0

    def close(self):
        self.closed += 1


class LiveAmountTests(unittest.TestCase):
    HOST = "cubicutilitybilling.com"

    def read(self, text):
        page = FakePage()
        capture = {"text_sample": text}
        with patch.object(house, "live_tab_capture",
                          return_value=(capture, {}, page)) as cap:
            try:
                result = house._live_amount_cents(self.HOST)
            finally:
                self.assertEqual(page.closed, 1)
        self.assertEqual(cap.call_args.args[0], self.HOST)
        return result

    def test_reads_exact_cents_and_closes_link(self):
        cents = self.read("Account 1234\nAmount Due $57.00\nPay now")
        self.assertEqual(cents, 5700)
        self.assertIsInstance(cents, int)

    def test_commas(self):
        self.assertEqual(self.read("Total Due $1,234.56"), 123456)

    def test_no_amount_refuses_and_closes(self):
        with self.assertRaises(tickets.Refused) as ctx:
            self.read("Welcome back. Nothing is owed here.")
        self.assertIn("no amount due found", ctx.exception.reason)

    def test_no_open_tab_refuses(self):
        with patch.object(house, "live_tab_capture", return_value=None):
            with self.assertRaises(tickets.Refused) as ctx:
                house._live_amount_cents(self.HOST)
        self.assertIn("no open tab for " + self.HOST, ctx.exception.reason)
        self.assertIn("amount not read from the page", ctx.exception.reason)


if __name__ == "__main__":
    unittest.main()
