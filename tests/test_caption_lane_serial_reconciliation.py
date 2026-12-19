import unittest
from astra_v2.caption_lane_serial_reconciliation import build_reconciliation_event

def fixtures():
    candidate = "candidate-1"
    entry = {
        "video_id": "abcdefghijk", "channel_id": "UC" + "x" * 22,
        "content_lane": "caption_only_nonfiction", "title": "Test short",
        "format": "short", "uploaded_at": "2026-12-19T06:00:00Z",
    }
    result = {
        "schema": "astra.caption.lane_upload_result.v1", "status": "public_upload_confirmed",
        "published": True, "privacy_status": "public", "upload_status": "processed",
        "automatic_retry": False, "attempt_id": "attempt-1", "candidate_id": candidate,
        "channel_id": entry["channel_id"], "video_id": entry["video_id"],
        "url": "https://www.youtube.com/watch?v=" + entry["video_id"],
        "title": entry["title"], "uploaded_at": entry["uploaded_at"],
    }
    attempt = {
        "schema": "astra.caption.lane_upload_attempt.v1",
        "status": "attempt_consumed_before_upload_call", "automatic_retry": False,
        "attempt_id": "attempt-1", "candidate_id": candidate,
        "channel_id": entry["channel_id"], "video_sha256": "a" * 64,
    }
    reconciliation = {
        "status": "caption_lane_publication_reconciled", "state_written": True,
        "duplicate_ledger_written": True, "candidate_id": candidate, "video_id": entry["video_id"],
    }
    return dict(
        reconciliation_result=reconciliation, upload_result=result, upload_attempt=attempt,
        state_snapshot={"version": 2, "published": {candidate: entry}},
        duplicate_snapshot={"schema_version": 1, "published": {candidate: entry}},
        state_commit_before="b" * 40, state_commit_after="c" * 40,
    )

class CaptionLaneSerialReconciliationTests(unittest.TestCase):
    def test_builds_event_only_after_both_ledgers_match(self):
        event = build_reconciliation_event(**fixtures())
        self.assertEqual(event["ledger_confirmation"], "state_and_duplicate_ledgers_match")
        self.assertEqual(event["privacy_status"], "public")
        self.assertEqual(event["processing_status"], "processed")

    def test_rejects_missing_duplicate_ledger_confirmation(self):
        data = fixtures()
        data["duplicate_snapshot"]["published"] = {}
        with self.assertRaisesRegex(ValueError, "duplicate_ledger_mismatch"):
            build_reconciliation_event(**data)

    def test_rejects_non_public_upload(self):
        data = fixtures()
        data["upload_result"]["privacy_status"] = "private"
        with self.assertRaisesRegex(ValueError, "not_public_processed"):
            build_reconciliation_event(**data)

    def test_rejects_stale_or_non_advancing_commit(self):
        data = fixtures()
        data["state_commit_after"] = data["state_commit_before"]
        with self.assertRaisesRegex(ValueError, "commit_not_advanced"):
            build_reconciliation_event(**data)

    def test_rejects_attempt_identity_mismatch(self):
        data = fixtures()
        data["upload_attempt"]["attempt_id"] = "different"
        with self.assertRaisesRegex(ValueError, "attempt_result_mismatch"):
            build_reconciliation_event(**data)

if __name__ == "__main__":
    unittest.main()
