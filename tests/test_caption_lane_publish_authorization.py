"""Tests for the separate one-video publication authorization boundary."""
import base64
import json
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_lane_publish_authorization import (
    verify_caption_lane_publish_authorization,
)

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
CHANNEL = "UC" + "a" * 22


class CaptionLanePublishAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.key = Ed25519PrivateKey.generate()
        self.public = base64.b64encode(self.key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        candidate = {
            "content_id": "candidate-1", "caption_duration_profile": "publisher_short_50_60_v1",
            "approved": False, "production_ready": False, "published": False,
        }
        (self.root / "candidate.json").write_text(json.dumps(candidate), encoding="utf-8")
        (self.root / "rayvan-short.mp4").write_bytes(b"video" * 400)
        captions = {
            "caption_duration_profile": "publisher_short_50_60_v1",
            "duration_profile_within_range": True, "duration_seconds": 55.0,
            "burned_in": True, "caption_coverage_complete": True,
            "captions": [{"caption": "A complete caption.", "start": 0.0, "end": 1.0}],
        }
        (self.root / "rayvan-short.captions.json").write_text(json.dumps(captions), encoding="utf-8")
        import hashlib
        hashes = {
            "candidate_sha256": hashlib.sha256((self.root / "candidate.json").read_bytes()).hexdigest(),
            "video_sha256": hashlib.sha256((self.root / "rayvan-short.mp4").read_bytes()).hexdigest(),
            "captions_sha256": hashlib.sha256((self.root / "rayvan-short.captions.json").read_bytes()).hexdigest(),
        }
        self.preview = {
            "schema": "astra.caption.lane_queue_write_preview.v1",
            "candidate_id": "candidate-1", "channel_id": CHANNEL,
            "queue_record": {"content_id": "candidate-1", "renderer": "caption_only"},
            "evidence": {**hashes,
                         "platform_preflight_status": "caption_lane_platform_preflight_verified_read_only",
                         "platform_evidence_expires_at": "2026-12-13T12:00:50+00:00"},
            "requires_separate_live_queue_activation": True,
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "queue_written": False, "published": False,
        }
        (self.root / "caption-lane-queue-write-preview.json").write_text(
            json.dumps(self.preview, sort_keys=True), encoding="utf-8")
        self.queue_auth = self.root / "queue-auth.json"
        self.queue_auth.write_text(json.dumps({"record": {"authorized_by": "release-person"},
                                               "signature_ed25519": "x"}))
        (self.root / "production-approval.json").write_text(json.dumps({"record": {
            "video_reviewer_id": "video-person", "editorial_reviewer_id": "editor-person",
            "av_qa_reviewer_id": "qa-person", "production_reviewer_id": "production-person"}}))
        self.auth_path = self.root / "publish-auth.json"
        self.write_auth()

    def tearDown(self):
        self.tmp.cleanup()

    def write_auth(self, **changes):
        preview_raw = (self.root / "caption-lane-queue-write-preview.json").read_bytes()
        record = {
            "schema": "astra.caption.lane_publish_authorization.v1",
            "decision": "authorize_one_public_caption_upload",
            "scope": "caption_lane_single_video_publication",
            "attempt_id": str(uuid.uuid4()), "candidate_id": "candidate-1",
            "channel_id": CHANNEL,
            "queue_write_preview_sha256": __import__("hashlib").sha256(preview_raw).hexdigest(),
            "candidate_sha256": self.preview["evidence"]["candidate_sha256"],
            "video_sha256": self.preview["evidence"]["video_sha256"],
            "captions_sha256": self.preview["evidence"]["captions_sha256"],
            "made_for_kids": False,
            "authorized_by": "final-publisher", "authorized_at": NOW.isoformat(),
            "expires_at": (NOW + timedelta(minutes=10)).isoformat(),
        }
        record.update(changes)
        signature = base64.b64encode(self.key.sign(_canonical(record))).decode()
        self.auth_path.write_text(json.dumps({"record": record, "signature_ed25519": signature}))

    def call(self, **kwargs):
        return verify_caption_lane_publish_authorization(
            bundle_dir=self.root, authorization_path=self.auth_path,
            publish_public_key=self.public, queue_authorization_path=self.queue_auth,
            release_public_key="release-key", independent_public_key="independent-key",
            editorial_public_key="editorial-key", qa_registry_path=self.root/"qa.json",
            qa_public_key="qa-key", production_public_key="production-key",
            platform_receipt_path=self.root/"platform.json", platform_public_key="platform-key",
            expected_channel_id=CHANNEL, now=NOW, **kwargs,
        )

    def patch_upstream(self):
        return (
            patch("astra_v2.caption_lane_publish_authorization.verify_caption_lane_release_authorization",
                  return_value={"status": "caption_lane_queue_integration_authorization_verified",
                                "candidate_id": "candidate-1"}),
            patch("astra_v2.caption_lane_publish_authorization.verify_caption_lane_platform_preflight",
                  return_value={"status": "caption_lane_platform_preflight_verified_read_only",
                                "candidate_id": "candidate-1", "channel_id": CHANNEL,
                                "evidence_expires_at": "2026-12-13T12:00:50+00:00"}),
        )

    def test_valid_authorization_is_one_attempt_only(self):
        p1, p2 = self.patch_upstream()
        with p1, p2:
            result = self.call()
        self.assertTrue(result["one_public_upload_authorized"])
        self.assertFalse(result["automatic_retry_authorized"])
        self.assertFalse(result["published"])

    def test_rejects_out_of_profile_caption_duration(self):
        captions_path = self.root / "rayvan-short.captions.json"
        captions = json.loads(captions_path.read_text(encoding="utf-8"))
        captions["duration_seconds"] = 37.94
        captions["duration_profile_within_range"] = False
        captions_path.write_text(json.dumps(captions), encoding="utf-8")
        import hashlib
        self.preview["evidence"]["captions_sha256"] = hashlib.sha256(captions_path.read_bytes()).hexdigest()
        (self.root / "caption-lane-queue-write-preview.json").write_text(
            json.dumps(self.preview, sort_keys=True), encoding="utf-8")
        self.write_auth()
        p1, p2 = self.patch_upstream()
        with p1, p2, self.assertRaisesRegex(ValueError, "duration_outside_profile"):
            self.call()

    def test_rejects_reviewer_identity_reuse(self):
        self.write_auth(authorized_by="qa-person")
        p1, p2 = self.patch_upstream()
        with p1, p2, self.assertRaisesRegex(ValueError, "must_be_independent"):
            self.call()

    def test_rejects_expired_authorization(self):
        self.write_auth(expires_at=(NOW - timedelta(seconds=1)).isoformat())
        p1, p2 = self.patch_upstream()
        with p1, p2, self.assertRaisesRegex(ValueError, "expired_or_overlong"):
            self.call()

    def test_rejects_missing_audience_classification(self):
        self.write_auth(made_for_kids="unknown")
        p1, p2 = self.patch_upstream()
        with p1, p2, self.assertRaisesRegex(ValueError, "audience_classification_required"):
            self.call()

    def test_rejects_media_hash_mismatch(self):
        self.write_auth(video_sha256="d"*64)
        p1, p2 = self.patch_upstream()
        with p1, p2, self.assertRaisesRegex(ValueError, "media_binding_mismatch"):
            self.call()

    def test_rejects_modified_queue_write_preview(self):
        self.preview["title"] = "Tampered"
        (self.root / "caption-lane-queue-write-preview.json").write_text(json.dumps(self.preview))
        p1, p2 = self.patch_upstream()
        with p1, p2, self.assertRaisesRegex(ValueError, "binding_mismatch"):
            self.call()

    def test_rejects_non_publishable_flags_promoted(self):
        self.preview["published"] = True
        (self.root / "caption-lane-queue-write-preview.json").write_text(json.dumps(self.preview))
        p1, p2 = self.patch_upstream()
        with p1, p2, self.assertRaisesRegex(ValueError, "must_remain_non_publishable"):
            self.call()


if __name__ == "__main__":
    unittest.main()
