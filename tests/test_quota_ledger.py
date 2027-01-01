import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from astra_v2.quota_ledger import (
    QuotaExhausted,
    QuotaLedger,
    QuotaLedgerError,
    pacific_date,
)

# 2027-01-01 04:06 IST == 2026-12-31 14:36 Pacific: quota day lags IST.
NOW = datetime(2026, 12, 31, 22, 36, tzinfo=timezone.utc)


class QuotaLedgerTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.path = Path(self.td.name) / "quota.json"

    def tearDown(self):
        self.td.cleanup()

    def ledger(self, **kw):
        return QuotaLedger(self.path, "rayvan-main", **kw)

    def test_pacific_date_keying(self):
        self.assertEqual(pacific_date(NOW), "2026-12-31")
        with self.assertRaises(QuotaLedgerError):
            pacific_date(datetime(2027, 1, 1))  # naive datetime refused

    def test_reserve_counts_immediately_and_persists(self):
        rec = self.ledger().reserve("videos.insert", now=NOW)
        self.assertEqual(rec["bucket"], "uploads")
        reopened = self.ledger()
        summary = reopened.summary(now=NOW)
        self.assertEqual(summary["buckets"]["uploads"]["spent"], 1)
        self.assertEqual(summary["buckets"]["uploads"]["remaining"], 99)
        self.assertFalse(summary["publisher_eligible"])

    def test_exhaustion_fails_closed_before_spending(self):
        ledger = self.ledger(limits={"uploads": 2})
        ledger.reserve("videos.insert", now=NOW)
        ledger.reserve("videos.insert", now=NOW)
        with self.assertRaises(QuotaExhausted):
            ledger.reserve("videos.insert", now=NOW)
        self.assertEqual(ledger.summary(now=NOW)["buckets"]["uploads"]["spent"], 2)

    def test_shared_bucket_units(self):
        ledger = self.ledger(limits={"shared": 500})
        ledger.reserve("captions.insert", now=NOW)   # 400 units
        ledger.reserve("thumbnails.set", now=NOW)    # 50 units
        with self.assertRaises(QuotaExhausted):
            ledger.reserve("captions.insert", now=NOW)  # 450+400 > 500
        self.assertEqual(ledger.summary(now=NOW)["buckets"]["shared"]["spent"], 450)

    def test_release_frees_but_commit_and_indeterminate_do_not(self):
        ledger = self.ledger()
        a = ledger.reserve("videos.insert", now=NOW)["reservation_id"]
        b = ledger.reserve("videos.insert", now=NOW)["reservation_id"]
        c = ledger.reserve("videos.insert", now=NOW)["reservation_id"]
        ledger.release(a)
        ledger.commit(b)
        ledger.mark_indeterminate(c)
        self.assertEqual(ledger.summary(now=NOW)["buckets"]["uploads"]["spent"], 2)
        for rid in (a, b, c):
            with self.assertRaises(QuotaLedgerError):
                ledger.release(rid)

    def test_unknown_method_and_reservation_refused(self):
        ledger = self.ledger()
        with self.assertRaises(QuotaLedgerError):
            ledger.reserve("videos.explode", now=NOW)
        with self.assertRaises(QuotaLedgerError):
            ledger.commit("no-such-id")

    def test_corrupt_or_foreign_ledger_never_resets(self):
        self.path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(QuotaLedgerError):
            self.ledger()
        self.path.write_text(json.dumps(
            {"version": 1, "credential_id": "someone-else", "days": {}}),
            encoding="utf-8")
        with self.assertRaises(QuotaLedgerError):
            self.ledger()
        self.path.write_text(json.dumps(
            {"version": 99, "credential_id": "rayvan-main", "days": {}}),
            encoding="utf-8")
        with self.assertRaises(QuotaLedgerError):
            self.ledger()

    def test_new_pacific_day_starts_fresh_but_keeps_history(self):
        ledger = self.ledger(limits={"uploads": 1})
        ledger.reserve("videos.insert", now=NOW)
        next_day = datetime(2027, 1, 1, 9, 0, tzinfo=timezone.utc)  # 01:00 PST
        ledger.reserve("videos.insert", now=next_day)
        self.assertEqual(ledger.summary(day="2026-12-31")
                         ["buckets"]["uploads"]["spent"], 1)
        self.assertEqual(ledger.summary(now=next_day)
                         ["buckets"]["uploads"]["spent"], 1)


if __name__ == "__main__":
    unittest.main()
