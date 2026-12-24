"""Tests for durable one-attempt caption publication reservations."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from astra_v2.caption_lane_attempt_ledger import (
    reserve_upload_attempt,
    verify_reserved_attempt,
)

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
CHANNEL = "UC" + "a" * 22
ATTEMPT = "123e4567-e89b-42d3-a456-426614174000"


class CaptionLaneAttemptLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ledger = self.root / "astra_caption_upload_attempts.json"
        self.authorization = self.root / "authorization.json"
        self.candidate = self.root / "candidate.json"
        self.video = self.root / "video.mp4"
        self.video.write_bytes(b"rendered video bytes")
        self.candidate.write_text(json.dumps({
            "content_id": "candidate-1",
            "approved": False,
            "production_ready": False,
            "published": False,
        }))
        self.authorization.write_text(json.dumps({
            "attempt_id": ATTEMPT,
            "candidate_id": "candidate-1",
            "channel_id": CHANNEL,
            "expires_at": "2026-12-24T12:10:00+00:00",
            "one_public_upload_authorized": True,
            "automatic_retry_authorized": False,
            "made_for_kids": False,
        }))

    def tearDown(self):
        self.tmp.cleanup()

    def reserve(self):
        return reserve_upload_attempt(
            ledger_path=self.ledger,
            authorization_path=self.authorization,
            candidate_path=self.candidate,
            video_path=self.video,
            expected_channel_id=CHANNEL,
            now=NOW,
        )

    def test_reserves_attempt_durably_before_upload(self):
        result = self.reserve()
        ledger = json.loads(self.ledger.read_text())
        self.assertEqual(result["status"], "caption_lane_upload_attempt_reserved")
        self.assertEqual(ledger["schema"], "astra.caption.lane_upload_attempt_ledger.v1")
        self.assertEqual(ledger["attempts"][ATTEMPT]["status"], "reserved_before_upload")
        self.assertFalse(ledger["attempts"][ATTEMPT]["automatic_retry"])

    def test_same_attempt_cannot_be_reserved_again_after_workflow_rerun(self):
        self.reserve()
        with self.assertRaisesRegex(ValueError, "attempt_already_consumed"):
            self.reserve()

    def test_new_authorization_cannot_reattempt_same_candidate(self):
        self.reserve()
        auth = json.loads(self.authorization.read_text())
        auth["attempt_id"] = "123e4567-e89b-42d3-a456-426614174001"
        self.authorization.write_text(json.dumps(auth))
        with self.assertRaisesRegex(ValueError, "candidate_attempt_already_consumed"):
            self.reserve()

    def test_execution_verification_requires_matching_durable_record(self):
        self.reserve()
        auth = json.loads(self.authorization.read_text())
        candidate = json.loads(self.candidate.read_text())
        row = verify_reserved_attempt(
            ledger_path=self.ledger,
            authorization=auth,
            candidate=candidate,
            video_path=self.video,
            expected_channel_id=CHANNEL,
        )
        self.assertEqual(row["attempt_id"], ATTEMPT)

    def test_verification_rejects_changed_video_after_reservation(self):
        self.reserve()
        self.video.write_bytes(b"different bytes")
        with self.assertRaisesRegex(ValueError, "identity_mismatch"):
            verify_reserved_attempt(
                ledger_path=self.ledger,
                authorization=json.loads(self.authorization.read_text()),
                candidate=json.loads(self.candidate.read_text()),
                video_path=self.video,
                expected_channel_id=CHANNEL,
            )

    def test_expired_authorization_is_not_consumed(self):
        with self.assertRaisesRegex(ValueError, "authorization_expired"):
            reserve_upload_attempt(
                ledger_path=self.ledger,
                authorization_path=self.authorization,
                candidate_path=self.candidate,
                video_path=self.video,
                expected_channel_id=CHANNEL,
                now=datetime(2026, 12, 24, 12, 20, tzinfo=timezone.utc),
            )
        self.assertFalse(self.ledger.exists())

    def test_wrong_channel_is_not_consumed(self):
        with self.assertRaisesRegex(ValueError, "channel_mismatch"):
            reserve_upload_attempt(
                ledger_path=self.ledger,
                authorization_path=self.authorization,
                candidate_path=self.candidate,
                video_path=self.video,
                expected_channel_id="UC" + "b" * 22,
                now=NOW,
            )
        self.assertFalse(self.ledger.exists())


if __name__ == "__main__":
    unittest.main()
