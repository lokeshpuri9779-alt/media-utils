import unittest
from datetime import datetime, timedelta, timezone

from astra_v2.feedback_health import (
    classify_error, feedback_is_stale, record_feedback_failure,
    record_feedback_success, sanitise_error,
)

NOW = datetime(2027, 1, 1, 4, 31, tzinfo=timezone.utc)


class FeedbackHealthTests(unittest.TestCase):
    def test_failure_is_durable_and_classified(self):
        state = {}
        rec = record_feedback_failure(state, RuntimeError("403 permission_error"), NOW)
        self.assertEqual(state["feedback_health"], rec)
        self.assertEqual(rec["status"], "error")
        self.assertEqual(rec["last_error_kind"], "permission_error")
        self.assertEqual(rec["last_error_http_status"], 403)
        self.assertEqual(rec["consecutive_failures"], 1)
        rec2 = record_feedback_failure(state, RuntimeError("403 again"), NOW)
        self.assertEqual(rec2["consecutive_failures"], 2)

    def test_secrets_redacted(self):
        err = RuntimeError("failed access_token=ya29.SECRETVALUE123 Bearer abc.def")
        self.assertNotIn("SECRETVALUE", sanitise_error(err))
        self.assertNotIn("abc.def", sanitise_error(err))

    def test_zero_query_cycle_is_degraded_not_ok(self):
        state = {}
        rec = record_feedback_success(
            state, {"status": "error", "videos_updated": 0, "queries_succeeded": 0}, NOW)
        self.assertEqual(rec["status"], "degraded")
        self.assertEqual(rec["last_success_at"], "")
        self.assertTrue(feedback_is_stale(state, NOW))

    def test_healthy_cycle_resets_and_is_fresh(self):
        state = {}
        record_feedback_failure(state, RuntimeError("403"), NOW)
        rec = record_feedback_success(
            state, {"status": "ok", "videos_updated": 12, "queries_succeeded": 33}, NOW)
        self.assertEqual(rec["status"], "ok")
        self.assertEqual(rec["consecutive_failures"], 0)
        self.assertFalse(feedback_is_stale(state, NOW + timedelta(hours=35)))
        self.assertTrue(feedback_is_stale(state, NOW + timedelta(hours=37)))

    def test_classify_variants(self):
        self.assertEqual(classify_error(RuntimeError("invalid_grant"))["kind"], "auth_error")
        self.assertEqual(classify_error(RuntimeError("429 quota"))["kind"], "quota_error")
        self.assertEqual(classify_error(RuntimeError("503 backend"))["kind"], "upstream_error")


if __name__ == "__main__":
    unittest.main()
