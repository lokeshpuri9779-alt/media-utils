"""Tests for strict, upload-free caption lane recovery evidence validation."""
import json
import tempfile
import unittest
from pathlib import Path

from astra_v2.caption_lane_recovery import read_recovery_evidence, validate_recovery_evidence


class CaptionLaneRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.attempt = {
            "schema": "astra.caption.lane_upload_attempt.v1",
            "status": "attempt_consumed_before_upload_call",
            "automatic_retry": False,
            "attempt_id": "attempt-1",
            "candidate_id": "candidate-1",
            "channel_id": "UC" + "a" * 22,
            "video_sha256": "a" * 64,
        }
        self.result = {
            "schema": "astra.caption.lane_upload_result.v1",
            "status": "public_upload_confirmed",
            "published": True,
            "privacy_status": "public",
            "upload_status": "processed",
            "automatic_retry": False,
            "attempt_id": "attempt-1",
            "candidate_id": "candidate-1",
            "channel_id": "UC" + "a" * 22,
            "video_id": "AbCdEf123_-",
            "url": "https://www.youtube.com/watch?v=AbCdEf123_-",
        }

    def test_accepts_matching_confirmed_public_processed_evidence(self):
        validated = validate_recovery_evidence(self.attempt, self.result)
        self.assertEqual(validated["video_id"], self.result["video_id"])
        self.assertEqual(validated["video_sha256"], "a" * 64)

    def test_rejects_attempt_result_identity_mismatch(self):
        for field in ("attempt_id", "candidate_id", "channel_id"):
            with self.subTest(field=field):
                result = dict(self.result, **{field: "different"})
                with self.assertRaisesRegex(ValueError, "identity_mismatch"):
                    validate_recovery_evidence(self.attempt, result)

    def test_rejects_unconsumed_attempt_and_retry_enabled(self):
        for changes in ({"status": "not_consumed"}, {"automatic_retry": True}):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    validate_recovery_evidence(dict(self.attempt, **changes), self.result)

    def test_rejects_private_or_unprocessed_result(self):
        for changes in ({"privacy_status": "private"}, {"upload_status": "uploaded"}):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, "not_confirmed_public_and_processed"):
                    validate_recovery_evidence(self.attempt, dict(self.result, **changes))

    def test_rejects_result_retry_enabled_or_not_published(self):
        for changes in ({"automatic_retry": True}, {"published": False}):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    validate_recovery_evidence(self.attempt, dict(self.result, **changes))

    def test_rejects_malformed_digest_video_id_and_url(self):
        cases = (
            (dict(self.attempt, video_sha256="z" * 64), self.result),
            (self.attempt, dict(self.result, video_id="../bad")),
            (self.attempt, dict(self.result, url="https://example.com/not-the-video")),
        )
        for attempt, result in cases:
            with self.subTest(attempt=attempt, result=result):
                with self.assertRaises(ValueError):
                    validate_recovery_evidence(attempt, result)

    def test_rejects_wrong_schema_and_missing_identity(self):
        with self.assertRaisesRegex(ValueError, "attempt_schema_invalid"):
            validate_recovery_evidence(dict(self.attempt, schema="wrong"), self.result)
        with self.assertRaises(ValueError):
            validate_recovery_evidence(self.attempt, dict(self.result, channel_id=""))

    def test_reads_bounded_regular_evidence_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            attempt_path, result_path = root / "attempt.json", root / "result.json"
            attempt_path.write_text(json.dumps(self.attempt))
            result_path.write_text(json.dumps(self.result))
            self.assertEqual(read_recovery_evidence(attempt_path, result_path)["video_id"], "AbCdEf123_-")
            result_path.write_text("x" * (1024 * 1024 + 1))
            with self.assertRaisesRegex(ValueError, "missing_or_invalid"):
                read_recovery_evidence(attempt_path, result_path)


    def test_rejects_missing_and_malformed_evidence_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            attempt_path = root / "attempt.json"
            result_path = root / "result.json"
            attempt_path.write_text(json.dumps(self.attempt))
            with self.assertRaisesRegex(ValueError, "missing_or_invalid"):
                read_recovery_evidence(attempt_path, result_path)
            result_path.write_text("{not-json")
            with self.assertRaisesRegex(ValueError, "unreadable"):
                read_recovery_evidence(attempt_path, result_path)

    def test_rejects_non_object_json_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            attempt_path, result_path = root / "attempt.json", root / "result.json"
            attempt_path.write_text("[]")
            result_path.write_text(json.dumps(self.result))
            with self.assertRaisesRegex(ValueError, "must_be_objects"):
                read_recovery_evidence(attempt_path, result_path)

    def test_rejects_symlinked_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real = root / "real.json"
            real.write_text(json.dumps(self.attempt))
            link = root / "attempt.json"
            link.symlink_to(real)
            result = root / "result.json"
            result.write_text(json.dumps(self.result))
            with self.assertRaisesRegex(ValueError, "missing_or_invalid"):
                read_recovery_evidence(link, result)


if __name__ == "__main__":
    unittest.main()
