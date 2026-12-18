"""Tests for signed external platform preflight; no API or queue writes."""
import base64
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_lane_platform_preflight import (
    SCHEMA, verify_caption_lane_platform_preflight,
)

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
CHANNEL = "UC" + "a" * 22


class CaptionLanePlatformPreflightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.key = Ed25519PrivateKey.generate()
        self.public = base64.b64encode(self.key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        self.preview = {
            "schema": "astra.caption.lane_queue_preview.v1",
            "candidate_id": "caption-001", "lane": "caption_only_nonfiction",
            "release_authorized": False, "production_approved": False,
            "production_ready": False, "publisher_eligible": False,
            "queue_written": False, "published": False,
            "evidence": {"candidate_sha256": "a" * 64, "video_sha256": "b" * 64,
                         "captions_sha256": "c" * 64},
        }
        self.fresh = {
            "schema": "astra.caption.lane_fresh_preflight.v1",
            "candidate_id": "caption-001", "publisher_eligibility_granted": False,
            "external_platform_quota_checked": False, "queue_written": False,
            "published": False,
        }
        self.preview_path = self.root / "caption-lane-queue-preview.json"
        self.fresh_path = self.root / "caption-lane-fresh-preflight.json"
        self.preview_path.write_text(json.dumps(self.preview), encoding="utf-8")
        self.fresh_path.write_text(json.dumps(self.fresh), encoding="utf-8")
        self.receipt_path = self.root / "platform-preflight.json"

    def tearDown(self):
        self.tmp.cleanup()

    def sign(self, **changes):
        checked = NOW - timedelta(seconds=10)
        record = {
            "schema": SCHEMA, "decision": "platform_preflight_clear",
            "observer_id": "api-observer-01", "channel_id": CHANNEL,
            "candidate_id": "caption-001",
            "preview_sha256": hashlib.sha256(self.preview_path.read_bytes()).hexdigest(),
            "fresh_preflight_sha256": hashlib.sha256(self.fresh_path.read_bytes()).hexdigest(),
            "candidate_sha256": "a" * 64, "video_sha256": "b" * 64,
            "captions_sha256": "c" * 64,
            "checked_at": checked.isoformat(),
            "expires_at": (checked + timedelta(seconds=50)).isoformat(),
            "history_complete": True, "matched_content_hashes": [],
            "matched_title_keys": [], "daily_limit": 9, "uploads_today": 2,
            "pending_uploads": 0, "minimum_spacing_minutes": 5,
            "last_public_upload_at": (NOW - timedelta(minutes=8)).isoformat(),
            "daily_limit_source": "operator_confirmed_youtube_studio",
            "pending_uploads_scope": "youtube_api_visible_processing_resources_plus_operator_session_check",
        }
        record.update(changes)
        document = {"record": record, "signature_ed25519": base64.b64encode(
            self.key.sign(_canonical(record))).decode()}
        self.receipt_path.write_text(json.dumps(document), encoding="utf-8")

    def verify(self, **changes):
        self.sign(**changes)
        return verify_caption_lane_platform_preflight(
            bundle_dir=self.root, receipt_path=self.receipt_path,
            trusted_public_key=self.public, expected_channel_id=CHANNEL, now=NOW)

    def test_accepts_valid_signed_external_evidence_without_publishing(self):
        result = self.verify()
        self.assertEqual(result["platform_duplicate_check"], "clear")
        self.assertEqual(result["platform_quota_and_spacing_check"], "clear")
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["queue_written"])
        self.assertFalse(result["published"])

    def test_rejects_stale_evidence(self):
        checked = NOW - timedelta(minutes=2)
        with self.assertRaisesRegex(ValueError, "evidence_stale"):
            self.verify(
                checked_at=checked.isoformat(),
                expires_at=(checked + timedelta(seconds=50)).isoformat(),
            )

    def test_rejects_duplicate_history_match(self):
        with self.assertRaisesRegex(ValueError, "duplicate_detected"):
            self.verify(matched_content_hashes=["b" * 64])

    def test_rejects_incomplete_history(self):
        with self.assertRaisesRegex(ValueError, "history_incomplete"):
            self.verify(history_complete=False)

    def test_rejects_quota_exhaustion_and_pending_upload(self):
        with self.assertRaisesRegex(ValueError, "daily_quota_blocked"):
            self.verify(uploads_today=9)
        self.receipt_path.unlink()
        with self.assertRaisesRegex(ValueError, "pending_upload_blocked"):
            self.verify(pending_uploads=1)

    def test_rejects_channel_and_hash_mismatch(self):
        with self.assertRaisesRegex(ValueError, "channel_mismatch"):
            self.verify(channel_id="UC" + "z" * 22)
        self.receipt_path.unlink()
        with self.assertRaisesRegex(ValueError, "media_digest_mismatch"):
            self.verify(video_sha256="d" * 64)

    def test_rejects_tampered_signature(self):
        self.sign()
        doc = json.loads(self.receipt_path.read_text())
        doc["record"]["uploads_today"] = 0
        self.receipt_path.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "signature_invalid"):
            verify_caption_lane_platform_preflight(
                bundle_dir=self.root, receipt_path=self.receipt_path,
                trusted_public_key=self.public, expected_channel_id=CHANNEL, now=NOW)


if __name__ == "__main__":
    unittest.main()
