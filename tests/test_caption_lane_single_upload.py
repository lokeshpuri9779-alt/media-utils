"""Tests for the one-attempt caption-only YouTube publisher."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_lane_single_upload import publish_caption_lane_once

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
        return {"privacyStatus": "public"}


class CaptionLaneSingleUploadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "candidate.json").write_text(json.dumps({
            "content_id": "candidate-1", "caption_duration_profile": "publisher_short_50_60_v1",
            "approved": False, "production_ready": False, "published": False,
        }))
        (self.root / "rayvan-short.mp4").write_bytes(b"video" * 400)
        (self.root / "rayvan-short.captions.json").write_text(json.dumps({
            "caption_duration_profile": "publisher_short_50_60_v1",
            "duration_profile_within_range": True, "duration_seconds": 55.0,
            "burned_in": True, "caption_coverage_complete": True,
            "captions": [{"caption": "A complete caption.", "start": 0.0, "end": 1.0}],
        }))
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
            "made_for_kids": False,
        }
        self.fake = FakeYoutube(CHANNEL)

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, execute=False):
        with patch("astra_v2.caption_lane_single_upload.verify_caption_lane_publish_authorization",
                   return_value=self.auth):
            return publish_caption_lane_once(
                bundle_dir=self.root, authorization_path=self.root/"publish-auth.json",
                publish_public_key="key", queue_authorization_path=self.root/"queue-auth.json",
                release_public_key="key", independent_public_key="key",
                editorial_public_key="key", qa_registry_path=self.root/"qa.json",
                qa_public_key="key", production_public_key="key",
                platform_receipt_path=self.root/"platform.json", platform_public_key="key",
                expected_channel_id=CHANNEL, execute=execute, now=NOW,
                youtube_factory=lambda expected: self.fake,
            )

    def test_dry_run_does_not_authorize_or_upload(self):
        result = self.call()
        self.assertEqual(result["status"], "dry_run_ready_no_upload")
        self.assertEqual(self.fake.upload_calls, 0)
        self.assertFalse((self.root / "caption-lane-upload-attempt.json").exists())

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

    def test_rejects_out_of_profile_duration_before_upload(self):
        captions_path = self.root / "rayvan-short.captions.json"
        captions = json.loads(captions_path.read_text(encoding="utf-8"))
        captions["duration_seconds"] = 37.94
        captions["duration_profile_within_range"] = False
        captions_path.write_text(json.dumps(captions), encoding="utf-8")
        import hashlib
        self.preview["evidence"]["captions_sha256"] = hashlib.sha256(captions_path.read_bytes()).hexdigest()
        (self.root / "caption-lane-queue-write-preview.json").write_text(json.dumps(self.preview))
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}):
            with self.assertRaisesRegex(ValueError, "duration_outside_profile"):
                self.call(execute=True)
        self.assertEqual(self.fake.upload_calls, 0)
        self.assertFalse((self.root / "caption-lane-upload-attempt.json").exists())

    def test_rejects_tampered_media_before_upload(self):
        (self.root / "rayvan-short.mp4").write_bytes(b"tampered")
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}):
            with self.assertRaisesRegex(ValueError, "file_digest_mismatch"):
                self.call(execute=True)
        self.assertEqual(self.fake.upload_calls, 0)

    def test_rejects_recent_duplicate_before_consuming_attempt(self):
        self.fake.recent = lambda channel: ({"candidate-1"}, set())
        with patch.dict(os.environ, {"ASTRA_CAPTION_LANE_EXECUTE": "1"}):
            with self.assertRaisesRegex(ValueError, "duplicate_detected"):
                self.call(execute=True)
        self.assertEqual(self.fake.upload_calls, 0)
        self.assertFalse((self.root / "caption-lane-upload-attempt.json").exists())


if __name__ == "__main__":
    unittest.main()
