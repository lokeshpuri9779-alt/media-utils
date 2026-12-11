"""Fail-closed tests for caption-only admission preflight."""
import unittest
from datetime import datetime, timezone, timedelta

from astra_v2.caption_admission_preflight import evaluate_caption_admission


NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
CANDIDATE = {
    "content_id": "caption-001", "title": "A short title",
    "description": "A reviewed description", "format": "short",
    "renderer": "caption_only", "approved": False,
    "production_ready": False, "published": False,
}


def state(**changes):
    value = {
        "version": 2, "day": "2026-12-12", "attempts": 0,
        "confirmed_today": 0, "last_attempt_at": "",
        "blocked_until": "", "published": {}, "pending": {},
    }
    value.update(changes)
    return value


class CaptionAdmissionPreflightTests(unittest.TestCase):
    def test_clean_snapshot_passes_but_never_promotes(self):
        result = evaluate_caption_admission(candidate=CANDIDATE, durable_state=state(), now=NOW)
        self.assertEqual(result["admission_preflight"], "pass")
        for key in ("production_approved", "production_ready", "publisher_eligible",
                    "queue_written", "published", "live_quota_checked"):
            self.assertFalse(result[key])

    def test_duplicate_published_id_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate_or_pending"):
            evaluate_caption_admission(candidate=CANDIDATE,
                durable_state=state(published={"caption-001": {"video_id": "x"}}), now=NOW)

    def test_duplicate_pending_id_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate_or_pending"):
            evaluate_caption_admission(candidate=CANDIDATE,
                durable_state=state(pending={"caption-001": {"status": "pending"}}), now=NOW)

    def test_any_pending_upload_blocks_new_candidate(self):
        result = evaluate_caption_admission(candidate=CANDIDATE,
            durable_state=state(pending={"other-content": {"status": "pending"}}), now=NOW)
        self.assertEqual(result["reason"], "pending_upload_processing")
        self.assertEqual(result["admission_preflight"], "blocked")

    def test_daily_cap_blocks(self):
        result = evaluate_caption_admission(candidate=CANDIDATE,
            durable_state=state(attempts=100), now=NOW)
        self.assertEqual(result["reason"], "daily_cap")

    def test_spacing_blocks(self):
        recent = (NOW - timedelta(minutes=2)).isoformat()
        result = evaluate_caption_admission(candidate=CANDIDATE,
            durable_state=state(last_attempt_at=recent), now=NOW)
        self.assertEqual(result["reason"], "min_interval")

    def test_quota_cooldown_blocks(self):
        later = (NOW + timedelta(hours=2)).isoformat()
        result = evaluate_caption_admission(candidate=CANDIDATE,
            durable_state=state(blocked_until=later), now=NOW)
        self.assertEqual(result["reason"], "quota_cooldown")

    def test_missing_or_malformed_history_fails_closed(self):
        for snapshot in (None, {}, {"version": 2, "published": [], "pending": {}, "attempts": 0, "day": "x"}):
            with self.subTest(snapshot=snapshot):
                with self.assertRaises(ValueError):
                    evaluate_caption_admission(candidate=CANDIDATE, durable_state=snapshot, now=NOW)

    def test_stale_day_fails_closed_instead_of_resetting_quota(self):
        with self.assertRaisesRegex(ValueError, "day_stale_or_future"):
            evaluate_caption_admission(candidate=CANDIDATE,
                durable_state=state(day="2026-12-11", attempts=0), now=NOW)

    def test_negative_attempt_count_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "attempt_count_invalid"):
            evaluate_caption_admission(candidate=CANDIDATE,
                durable_state=state(attempts=-1), now=NOW)

    def test_malformed_timestamp_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "time_invalid"):
            evaluate_caption_admission(candidate=CANDIDATE,
                durable_state=state(last_attempt_at="yesterday"), now=NOW)

    def test_candidate_must_be_review_only(self):
        bad = {**CANDIDATE, "approved": True}
        with self.assertRaisesRegex(ValueError, "review_only"):
            evaluate_caption_admission(candidate=bad, durable_state=state(), now=NOW)

    def test_limits_cannot_be_weakened(self):
        with self.assertRaises(ValueError):
            evaluate_caption_admission(candidate=CANDIDATE, durable_state=state(),
                now=NOW, min_spacing_minutes=1)


if __name__ == "__main__":
    unittest.main()
