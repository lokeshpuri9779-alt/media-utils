"""Tests for separately signed caption-lane release authorization."""
import base64
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_lane_release_authorization import (
    SCHEMA, SCOPE, verify_caption_lane_release_authorization,
)

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)


class CaptionLaneReleaseAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        self.preview = {
            "schema": "astra.caption.lane_queue_preview.v1",
            "candidate_id": "caption-release-01",
            "lane": "caption_only_nonfiction",
            "queue_record_preview": {
                "content_id": "caption-release-01",
                "caption_qa": {
                    "scene_coverage_complete": True, "scene_count": 1,
                    "scene_coverage_scope": "source_scene_text_mapping_only",
                },
            },
            "release_authorization_required": True,
            "release_authorized": False,
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "queue_written": False, "published": False,
        }
        self.preview_path = self.bundle / "caption-lane-queue-preview.json"
        self.preview_path.write_text(json.dumps(self.preview, sort_keys=True), encoding="utf-8")
        (self.bundle / "production-approval.json").write_text(json.dumps({
            "record": {
                "video_reviewer_id": "video-01",
                "editorial_reviewer_id": "editor-01",
                "av_qa_reviewer_id": "qa-01",
                "production_reviewer_id": "production-01",
            },
            "signature_ed25519": "placeholder",
        }), encoding="utf-8")
        self.key = Ed25519PrivateKey.generate()
        public = self.key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.public_b64 = base64.b64encode(public).decode("ascii")
        self.auth_path = self.root / "release-authorization.json"
        self.production_verified = {
            "verified": True, "candidate_id": "caption-release-01",
            "caption_qa": {
                "scene_coverage_complete": True, "scene_count": 1,
                "scene_coverage_scope": "source_scene_text_mapping_only",
            },
        }

    def tearDown(self):
        self.tmp.cleanup()

    def sign(self, *, signer="release-01", expires=None, preview_hash=None):
        record = {
            "schema": SCHEMA,
            "decision": "authorize_caption_lane_queue_integration",
            "scope": SCOPE,
            "candidate_id": self.preview["candidate_id"],
            "preview_sha256": preview_hash or hashlib.sha256(self.preview_path.read_bytes()).hexdigest(),
            "authorized_by": signer,
            "authorized_at": "2026-12-13T11:55:00+00:00",
            "expires_at": expires or "2026-12-13T18:00:00+00:00",
        }
        self.auth_path.write_text(json.dumps({
            "record": record,
            "signature_ed25519": base64.b64encode(self.key.sign(_canonical(record))).decode("ascii"),
        }), encoding="utf-8")

    def verify(self):
        with patch("astra_v2.caption_lane_release_authorization.verify_caption_production_approval",
                   return_value=self.production_verified):
            return verify_caption_lane_release_authorization(
                bundle_dir=self.bundle, authorization_path=self.auth_path,
                release_public_key=self.public_b64, independent_public_key="video",
                editorial_public_key="editorial", qa_registry_path=self.root / "qa.json",
                qa_public_key="qa", production_public_key="production", now=NOW)

    def test_accepts_valid_independent_authorization_without_publishing(self):
        self.sign()
        result = self.verify()
        self.assertTrue(result["queue_integration_authorized"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["queue_written"])
        self.assertFalse(result["published"])

    def test_rejects_missing_independent_scene_coverage(self):
        self.production_verified["caption_qa"]["scene_coverage_complete"] = False
        self.sign()
        with self.assertRaisesRegex(ValueError, "release_scene_coverage_not_verified"):
            self.verify()

    def test_rejects_preview_scene_qa_mismatch(self):
        self.preview["queue_record_preview"]["caption_qa"]["scene_count"] = 2
        self.preview_path.write_text(json.dumps(self.preview, sort_keys=True), encoding="utf-8")
        self.sign()
        with self.assertRaisesRegex(ValueError, "release_scene_qa_mismatch"):
            self.verify()

    def test_rejects_preview_hash_mismatch(self):
        self.sign(preview_hash="0" * 64)
        with self.assertRaisesRegex(ValueError, "binding_mismatch"):
            self.verify()

    def test_rejects_expired_authorization(self):
        self.sign(expires="2026-12-13T11:59:59+00:00")
        with self.assertRaisesRegex(ValueError, "expired"):
            self.verify()

    def test_rejects_reused_reviewer_identity(self):
        self.sign(signer="VIDEO-01")
        with self.assertRaisesRegex(ValueError, "must_be_independent"):
            self.verify()

    def test_rejects_tampered_signature(self):
        self.sign()
        doc = json.loads(self.auth_path.read_text())
        doc["record"]["scope"] = "publish_anything"
        self.auth_path.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "binding_mismatch"):
            self.verify()

    def test_rejects_overlong_validity_window(self):
        self.sign(expires="2026-12-15T12:00:00+00:00")
        with self.assertRaisesRegex(ValueError, "validity_invalid"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
