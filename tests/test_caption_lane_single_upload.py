"""Tests for the one-attempt caption-only YouTube publisher."""
import json
import os
import tempfile
from unittest.mock import patch as mock_patch
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_lane_single_upload import publish_caption_lane_once, probe_video_duration
from astra_v2.caption_lane_attempt_ledger import reserve_upload_attempt

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
CHANNEL = "UC" + "a" * 22


class FakeYoutube:
    def __init__(self, expected):
        self.expected = expected
        self.upload_calls = 0
        self.authorized = False
        self.made_for_kids = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def authorize(self):
        self.authorized = True
        return {"id": self.expected}

    def recent(self, channel):
        return set(), set()

    def upload(self, video, title, description, synthetic=False, made_for_kids=None):
        self.upload_calls += 1
        self.made_for_kids = made_for_kids
        return "video_123456"

    def status(self, video_id):
        return {"privacyStatus": "public", "uploadStatus": "processed"}


class CaptionLaneSingleUploadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "candidate.json").write_text(json.dumps({
            "content_id": "candidate-1", "approved": False,
            "production_ready": False, "published": False,
        }))
        (self.root / "rayvan-short.mp4").write_bytes(b"video" * 400)
        (self.root / "rayvan-short.captions.json").write_text('{"captions":[]}')
        import hashlib
        hashes = {name: hashlib.sha256((self.root / filename).read_bytes()).hexdigest()
                  for name, filename in (("candidate_sha256", "candidate.json"),
                                         ("video_sha256", "rayvan-short.mp4"),
                                         ("captions_sha256", "rayvan-short.captions.json"))}
        self.preview = {
            "schema": "astra.caption.lane_queue_write_preview.v1",
            "candidate_id": "candidate-1", "channel_id": CHANNEL,
            "queue_record": {"content_id": "candidate-1", "title": "A Science Short",
                             "description": "A factual explainer.", "genre": "nonfiction",
                             "format": "short", "renderer": "caption_only"},
            "evidence": {**hashes, "platform_preflight_status":
                         "caption_lane_platform_preflight_verified_read_only",
                         "platform_evidence_expires_at": "2026-12-13T12:00:50+00:00"},
            "requires_separate_live_queue_activation": True,
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "queue_written": False, "published": False,
        }
        (self.root / "caption-lane-queue-write-preview.json").write_text(json.dumps(self.preview))
        self.auth = {
            "status": "caption_lane_single_upload_authorization_verified",
            "attempt_id": "123e4567-e89b-42d3-a456-426614174000",
            "candidate_id": "candidate-1", "channel_id": CHANNEL,
            "expires_at": "2026-12-13T12:10:00+00:00",
            "one_public_upload_authorized": True, "automatic_retry_authorized": False,
            "scene_coverage_complete": True, "scene_count": 1,
            "made_for_kids": False,
        }
        self.fake = FakeYoutube(CHANNEL)
        self.ledger_path = self.root / "astra_caption_upload_attempts.json"
        self.duration_patch = patch(
            "astra_v2.caption_lane_single_upload.probe_video_duration",
            return_value=12.5,
        )
        self.duration_patch.start()

    def tearDown(self):
        self.duration_patch.stop()
        self.tmp.cleanup()

    def reserve_attempt(self):
        self.authorization = self.root / "publish-auth.json"
        self.authorization.write_text(json.dumps(self.auth))
        return reserve_upload_attempt(
            ledger_path=self.ledger_path,
            authorization_path=self.authorization,
            candidate_path=self.root / "candidate.json",
            video_path=self.root / "rayvan-short.mp4",
            expected_channel_id=CHANNEL,
            now=NOW,
        )

    def call(self, execute=False, reserve=True, **kwargs):
        with patch("astra_v2.caption_lane_single_upload.verify_caption_lane_publish_authorization",
                   return_value=self.auth):
            if execute and os.environ.get("ASTRA_CAPTION_LANE_EXECUTE") == "1":
                # Mirror the workflow: validate the signed bundle without upload,
                # then durably consume the attempt before live execution.
                publish_caption_lane_once(
                    bundle_dir=self.root, authorization_path=self.root/"publish-auth.json",
                    publish_public_key="key", queue_authorization_path=self.root/"queue-auth.json",
                    release_public_key="key", independent_public_key="key",
                    editorial_public_key="key", qa_registry_path=self.root/"qa.json",
                    qa_public_key="key", production_public_key="key",
                    platform_receipt_path=self.root/"platform.json", platform_public_key="key",
                    expected_channel_id=CHANNEL, execute=False, now=NOW,
                    youtube_factory=lambda expected: self.fake,
                )
                if reserve:
                    self.reserve_attempt()
            return publish_caption_lane_once(
                bundle_dir=self.root, authorization_path=self.root/"publish-auth.json",
                publish_public_key="key", queue_authorization_path=self.root/"queue-auth.json",
                release_public_key="key", independent_public_key="key",
                editorial_public_key="key", qa_registry_path=self.root/"qa.json",
                qa_public_key="key", production_public_key="key",
                platform_receipt_path=self.root/"platform.json", platform_public_key="key",
                expected_channel_id=CHANNEL, execute=execute, now=NOW,
                youtube_factory=lambda expected: self.fake,
                attempt_ledger_path=self.ledger_path if execute and self.ledger_path.exists() else None,
                **kwargs,
            )

    def test_duration_just_below_60_seconds_is_accepted_for_review(self):
        self.duration_patch.return_value = 59.999
        result = self.call()
        self.assertEqual(result["status"], "dry_run_ready_no_upload")
        self.assertEqual(self.fake.upload_calls, 0)

    def test_dry_run_does_not_authorize_or_upload(self):
        result = self.call()
        self.assertEqual(result["status"], "dry_run_ready_no_upload")
        self.assertEqual(self.fake.upload_calls, 0)
        self.assertFalse((self.root / "caption-lane-upload-attempt.json").exists())

    def test_rejects_missing_scene_coverage_before_upload(self):
        self.auth["scene_coverage_complete"] = False
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}):
            with self.assertRaisesRegex(ValueError, "single_upload_scene_coverage_not_verified"):
                self.call(execute=True)
        self.assertEqual(self.fake.upload_calls, 0)

    def test_live_upload_requires_explicit_environment_switch(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "execution_switch_not_enabled"):
                self.call(execute=True)
        self.assertEqual(self.fake.upload_calls, 0)

    def test_live_upload_once_and_confirm_public_status(self):
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}):
            result = self.call(execute=True)
        self.assertEqual(result["status"], "public_upload_confirmed")
        self.assertEqual(result["url"], "https://www.youtube.com/watch?v=video_123456")
        self.assertEqual(self.fake.upload_calls, 1)
        self.assertIs(self.fake.made_for_kids, False)
        self.assertTrue((self.root / "caption-lane-upload-attempt.json").is_file())
        self.assertTrue((self.root / "caption-lane-upload-result.json").is_file())
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}):
            with self.assertRaisesRegex(ValueError, "attempt_already_consumed"):
                self.call(execute=True)
        self.assertEqual(self.fake.upload_calls, 1)

    def test_polls_until_public_upload_is_processed(self):
        statuses = iter([
            {"privacyStatus": "public", "uploadStatus": "uploaded"},
            {"privacyStatus": "public", "uploadStatus": "processed"},
        ])
        calls = []
        self.fake.status = lambda video_id: (calls.append(video_id) or next(statuses))
        self.reserve_attempt()
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}):
            with mock_patch("astra_v2.caption_lane_single_upload.time.sleep") as sleep, patch(
                "astra_v2.caption_lane_single_upload.verify_caption_lane_publish_authorization",
                return_value=self.auth,
            ):
                result = publish_caption_lane_once(
                    bundle_dir=self.root, authorization_path=self.root/"publish-auth.json",
                    publish_public_key="key", queue_authorization_path=self.root/"queue-auth.json",
                    release_public_key="key", independent_public_key="key",
                    editorial_public_key="key", qa_registry_path=self.root/"qa.json",
                    qa_public_key="key", production_public_key="key",
                    platform_receipt_path=self.root/"platform.json", platform_public_key="key",
                    expected_channel_id=CHANNEL, execute=True, now=NOW,
                    youtube_factory=lambda expected: self.fake,
                    attempt_ledger_path=self.ledger_path,
                )
        self.assertEqual(result["status"], "public_upload_confirmed")
        self.assertEqual(result["upload_status"], "processed")
        self.assertEqual(len(calls), 2)
        sleep.assert_called_once_with(15)
        self.assertEqual(self.fake.upload_calls, 1)

    def test_does_not_confirm_public_until_upload_is_processed(self):
        self.fake.status = lambda video_id: {"privacyStatus": "public", "uploadStatus": "uploaded"}
        self.reserve_attempt()
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}):
            with mock_patch("astra_v2.caption_lane_single_upload.time.sleep"), patch(
                "astra_v2.caption_lane_single_upload.verify_caption_lane_publish_authorization",
                return_value=self.auth,
            ):
                result = publish_caption_lane_once(
                    bundle_dir=self.root, authorization_path=self.root/"publish-auth.json",
                    publish_public_key="key", queue_authorization_path=self.root/"queue-auth.json",
                    release_public_key="key", independent_public_key="key",
                    editorial_public_key="key", qa_registry_path=self.root/"qa.json",
                    qa_public_key="key", production_public_key="key",
                    platform_receipt_path=self.root/"platform.json", platform_public_key="key",
                    expected_channel_id=CHANNEL, execute=True, now=NOW,
                    youtube_factory=lambda expected: self.fake,
                    processing_poll_attempts=1,
                    attempt_ledger_path=self.ledger_path,
                )
        self.assertEqual(result["status"], "upload_created_public_status_unconfirmed")
        self.assertFalse(result["published"])
        self.assertEqual(result["privacy_status"], "public")
        self.assertEqual(result["upload_status"], "uploaded")
        self.assertEqual(self.fake.upload_calls, 1)

    def test_preserves_video_id_when_status_readback_fails(self):
        self.fake.status = lambda video_id: (_ for _ in ()).throw(RuntimeError("readback unavailable"))
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}):
            result = self.call(execute=True)
        self.assertEqual(result["status"], "upload_status_check_indeterminate")
        self.assertEqual(result["video_id"], "video_123456")
        self.assertEqual(result["url"], "https://www.youtube.com/watch?v=video_123456")
        self.assertEqual(result["status_check_error"], "RuntimeError")
        self.assertFalse(result["published"])
        self.assertEqual(self.fake.upload_calls, 1)

    def test_rejects_tampered_media_before_upload(self):
        (self.root / "rayvan-short.mp4").write_bytes(b"tampered")
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}):
            with self.assertRaisesRegex(ValueError, "file_digest_mismatch"):
                self.call(execute=True)
        self.assertEqual(self.fake.upload_calls, 0)

    def test_recent_duplicate_consumes_durable_attempt_without_upload(self):
        self.fake.recent = lambda channel: ({"candidate-1"}, set())
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}):
            with self.assertRaisesRegex(ValueError, "duplicate_detected"):
                self.call(execute=True)
        self.assertEqual(self.fake.upload_calls, 0)
        self.assertFalse((self.root / "caption-lane-upload-attempt.json").exists())
        self.assertTrue(self.ledger_path.is_file())


    def test_attempt_marker_fsync_failure_blocks_upload(self):
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}), patch(
            "astra_v2.caption_lane_single_upload._write_once",
            side_effect=OSError("simulated durability failure"),
        ):
            with self.assertRaisesRegex(OSError, "durability failure"):
                self.call(execute=True)
        self.assertEqual(self.fake.upload_calls, 0)
        self.assertFalse((self.root / "caption-lane-upload-attempt.json").exists())
        self.assertTrue(self.ledger_path.is_file())

    def test_live_execution_requires_durable_attempt_ledger(self):
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}):
            with self.assertRaisesRegex(ValueError, "durable_attempt_ledger_required"):
                self.call(execute=True, reserve=False)
        self.assertEqual(self.fake.upload_calls, 0)



class CaptionVideoDurationProbeTests(unittest.TestCase):
    def test_exactly_60_seconds_is_rejected(self):
        fake_result = type("ProbeResult", (), {"stdout": json.dumps({"format": {"duration": "60.0"}})})()
        with mock_patch("astra_v2.caption_lane_single_upload.subprocess.run", return_value=fake_result):
            with self.assertRaisesRegex(ValueError, "video_duration_must_be_strictly_under_60_seconds"):
                probe_video_duration("candidate.mp4")

    def test_duration_over_60_seconds_is_rejected(self):
        fake_result = type("ProbeResult", (), {"stdout": json.dumps({"format": {"duration": "60.001"}})})()
        with mock_patch("astra_v2.caption_lane_single_upload.subprocess.run", return_value=fake_result):
            with self.assertRaisesRegex(ValueError, "video_duration_must_be_strictly_under_60_seconds"):
                probe_video_duration("candidate.mp4")


if __name__ == "__main__":
    unittest.main()
