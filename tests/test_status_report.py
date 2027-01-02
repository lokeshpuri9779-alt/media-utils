import unittest
from datetime import datetime, timezone

from astra_v2.status_report import build_status_report

NOW = datetime(2027, 1, 2, 10, 0, tzinfo=timezone.utc)


def state():
    return {
        "day": "2027-01-02",
        "attempts": 2,
        "confirmed_today": 2,
        "blocked_until": "",
        "quota_reason": "",
        "pending": {},
        "published": {
            "pkg-short": {
                "video_id": "abc123",
                "title": "The Fox and the Whispering Leaves",
                "format": "short",
                "uploaded_at": "2027-01-02T08:31:02+00:00",
                "confirmed_at": "2027-01-02T08:33:51+00:00",
                "story_beats": [{"duration": 2.1}] * 4,
            },
            "pkg-long": {
                "video_id": "def456",
                "title": "A Long Episode",
                "format": "long",
                "uploaded_at": "2027-01-02T07:00:00+00:00",
                "confirmed_at": "2027-01-02T07:05:00+00:00",
            },
        },
    }


class StatusReportTests(unittest.TestCase):
    def test_receipts_split_and_last(self):
        r = build_status_report(state(), now=NOW)
        self.assertTrue(r["report_only"])
        self.assertFalse(r["publisher_eligible"])
        self.assertEqual(r["uploads"]["confirmed_shorts"], 1)
        self.assertEqual(r["uploads"]["confirmed_long"], 1)
        self.assertTrue(r["uploads"]["counters_clean"])
        self.assertEqual(r["uploads"]["last_receipt"]["video_id"], "abc123")

    def test_duration_gap_flags_short_beats(self):
        r = build_status_report(state(), now=NOW)
        gap = r["duration_gap"]
        self.assertEqual(gap["scored_shorts"], 1)
        self.assertEqual(gap["under_target"][0]["beat_seconds"], 8.4)
        self.assertTrue(gap["all_scored_under_target"])

    def test_supply_unknown_stays_unknown(self):
        r = build_status_report(state(), now=NOW)
        self.assertFalse(r["supply"]["known"])
        self.assertIsNone(r["supply"]["eligible"])

    def test_supply_summary_top_reason(self):
        diag = {"eligible": 91, "blocked": 206,
                "blocked_reasons": {"narrative_duplicate": 136,
                                    "other": 70}}
        r = build_status_report(state(), supply_diagnostic=diag, now=NOW)
        self.assertTrue(r["supply"]["known"])
        self.assertEqual(r["supply"]["eligible"], 91)
        self.assertEqual(r["supply"]["top_block_reason"],
                         {"reason": "narrative_duplicate", "count": 136})

    def test_long_plan_safe_defaults_zero(self):
        r = build_status_report(state(), now=NOW)
        self.assertEqual(r["long_plan"]["long_cap_per_day"], 0)
        self.assertFalse(r["long_plan"]["publisher_eligible"])
        self.assertTrue(r["long_plan"]["blockers"])

    def test_analytics_unverified_by_default(self):
        r = build_status_report(state(), now=NOW)
        self.assertEqual(r["analytics"]["status"], "unverified")
        r2 = build_status_report(
            state(), verified_analytics={"views": 123}, now=NOW)
        self.assertEqual(r2["analytics"], {"views": 123})

    def test_malformed_state_fails_closed(self):
        r = build_status_report(None, now=NOW)
        self.assertFalse(r["uploads"]["counters_clean"])
        self.assertEqual(r["uploads"]["confirmed_shorts"], 0)
        self.assertFalse(r["publisher_eligible"])

    def test_counter_drift_surfaced_not_quoted(self):
        s = state()
        s["confirmed_today"] = 9
        r = build_status_report(s, now=NOW)
        self.assertFalse(r["uploads"]["counters_clean"])
        self.assertEqual(r["uploads"]["confirmed_shorts"], 1)


if __name__ == "__main__":
    unittest.main()
