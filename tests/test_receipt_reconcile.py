import copy
import unittest
from datetime import datetime, timezone

from astra_v2.receipt_reconcile import reconcile_receipts

NOW = datetime(2027, 1, 2, 9, 0, tzinfo=timezone.utc)


def receipt(video_id="vid00000001", title="A Short", fmt="short",
            confirmed="2027-01-02T00:11:00+00:00", **overrides):
    entry = {
        "video_id": video_id,
        "title": title,
        "format": fmt,
        "confirmed_at": confirmed,
        "uploaded_at": confirmed,
    }
    entry.update(overrides)
    return entry


def state(**overrides):
    base = {
        "day": "2027-01-02",
        "attempts": 2,
        "confirmed_today": 2,
        "blocked_until": "",
        "quota_reason": "",
        "published": {
            "pkg-1": receipt(),
            "pkg-2": receipt(video_id="vid00000002", title="Another",
                             confirmed="2027-01-02T00:34:00+00:00"),
            "pkg-old": receipt(video_id="vid00000003", title="Yesterday",
                               confirmed="2027-01-01T20:00:00+00:00"),
        },
        "pending": {},
    }
    base.update(overrides)
    return base


class ReconcileReceiptsTests(unittest.TestCase):
    def test_clean_state_recounts_only_today(self):
        report = reconcile_receipts(state(), now=NOW)
        self.assertTrue(report["clean"], report["problems"])
        self.assertEqual(report["confirmed_shorts"], 2)
        self.assertEqual(report["confirmed_long"], 0)
        self.assertEqual([r["video_id"] for r in report["confirmed_receipts"]],
                         ["vid00000001", "vid00000002"])
        self.assertFalse(report["publisher_eligible"])
        self.assertTrue(report["report_only"])

    def test_counter_mismatch_is_flagged_not_trusted(self):
        report = reconcile_receipts(state(confirmed_today=6, attempts=6),
                                    now=NOW)
        self.assertFalse(report["clean"])
        self.assertIn("confirmed_today_mismatch:counter=6:receipts=2",
                      report["problems"])

    def test_long_form_counted_separately(self):
        s = state()
        s["published"]["pkg-long"] = receipt(
            video_id="vid00000009", title="Long one", fmt="long",
            confirmed="2027-01-02T05:00:00+00:00")
        s["confirmed_today"] = 3
        s["attempts"] = 3
        report = reconcile_receipts(s, now=NOW)
        self.assertTrue(report["clean"], report["problems"])
        self.assertEqual((report["confirmed_shorts"],
                          report["confirmed_long"]), (2, 1))

    def test_duplicate_video_id_flagged(self):
        s = state()
        s["published"]["pkg-dup"] = receipt(
            confirmed="2027-01-02T01:00:00+00:00")
        report = reconcile_receipts(s, now=NOW)
        self.assertTrue(any(p.startswith("duplicate_video_id:vid00000001")
                            for p in report["problems"]))

    def test_missing_video_id_and_bad_timestamp_flagged(self):
        s = state()
        s["published"]["pkg-bad"] = receipt(video_id="")
        s["published"]["pkg-bad2"] = receipt(video_id="vid00000007",
                                             confirmed="not-a-time")
        report = reconcile_receipts(s, now=NOW)
        self.assertIn("receipt_missing_video_id:pkg-bad", report["problems"])
        self.assertIn("receipt_bad_confirmed_at:pkg-bad2",
                      report["problems"])
        self.assertEqual(report["confirmed_shorts"], 2)

    def test_future_receipt_flagged(self):
        s = state()
        s["published"]["pkg-future"] = receipt(
            video_id="vid00000008", confirmed="2027-01-02T23:00:00+00:00")
        report = reconcile_receipts(s, now=NOW)
        self.assertIn("receipt_confirmed_in_future:pkg-future",
                      report["problems"])

    def test_pending_also_published_and_quota_block_flagged(self):
        report = reconcile_receipts(
            state(pending={"pkg-1": {}}, quota_reason="quota_exceeded"),
            now=NOW)
        self.assertIn("pending_also_published:pkg-1", report["problems"])
        self.assertIn("quota_block_present:quota_exceeded",
                      report["problems"])
        self.assertEqual(report["pending_count"], 1)

    def test_attempts_below_confirmed_flagged(self):
        report = reconcile_receipts(state(attempts=1), now=NOW)
        self.assertTrue(any(p.startswith("attempts_below_confirmed")
                            for p in report["problems"]))

    def test_malformed_state_fails_closed(self):
        for bad in (None, [], "x"):
            report = reconcile_receipts(bad, now=NOW)
            self.assertFalse(report["clean"])
        report = reconcile_receipts({}, now=NOW)
        self.assertFalse(report["clean"])
        self.assertIn("missing_day", report["problems"])

    def test_state_is_not_mutated(self):
        s = state()
        snapshot = copy.deepcopy(s)
        reconcile_receipts(s, now=NOW)
        self.assertEqual(s, snapshot)

    def test_explicit_other_day_skips_counter_check(self):
        report = reconcile_receipts(state(), day="2027-01-01", now=NOW)
        self.assertTrue(report["clean"], report["problems"])
        self.assertEqual(report["confirmed_shorts"], 1)


if __name__ == "__main__":
    unittest.main()
