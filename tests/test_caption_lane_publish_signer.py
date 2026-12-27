import base64
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_lane_publish_signer import sign_caption_lane_publish_authorization

NOW = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
CHANNEL = "UC" + "a" * 22


class CaptionLanePublishSignerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        self.key = Ed25519PrivateKey.generate()
        public = self.key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.public_b64 = base64.b64encode(public).decode("ascii")
        self.private_path = self.root / "publish.pem"
        self.private_path.write_bytes(self.key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
        self.private_path.chmod(0o600)
        self.public_path = self.root / "publish.pub"
        self.public_path.write_text(self.public_b64, encoding="ascii")
        preview = {
            "schema": "astra.caption.lane_queue_write_preview.v1",
            "candidate_id": "candidate-1", "channel_id": CHANNEL,
            "evidence": {"candidate_sha256": "a" * 64,
                         "video_sha256": "b" * 64,
                         "captions_sha256": "c" * 64},
        }
        (self.bundle / "caption-lane-queue-write-preview.json").write_text(
            json.dumps(preview, sort_keys=True), encoding="utf-8")
        (self.bundle / "production-approval.json").write_text(json.dumps({
            "record": {"video_reviewer_id": "video-reviewer",
                       "editorial_reviewer_id": "editorial-reviewer",
                       "av_qa_reviewer_id": "qa-reviewer",
                       "production_reviewer_id": "production-reviewer"}}))
        self.queue_auth = self.root / "queue-auth.json"
        self.queue_auth.write_text(json.dumps({
            "record": {"authorized_by": "release-reviewer"}}))
        self.output = self.root / "publish-authorization.json"
        self.kwargs = {
            "bundle_dir": self.bundle,
            "output_path": self.output,
            "queue_authorization_path": self.queue_auth,
            "release_public_key": "release-key",
            "independent_public_key": "independent-key",
            "editorial_public_key": "editorial-key",
            "qa_registry_path": self.root / "qa.json",
            "qa_public_key": "qa-key",
            "production_public_key": "production-key",
            "platform_receipt_path": self.root / "platform.json",
            "platform_public_key": "platform-key",
            "expected_channel_id": CHANNEL,
            "publish_private_key_path": self.private_path,
            "publish_public_key_path": self.public_path,
            "authorized_by": "final-authorizer",
            "made_for_kids": False,
            "now": NOW,
        }

    def tearDown(self):
        self.tmp.cleanup()

    def patches(self):
        release = patch(
            "astra_v2.caption_lane_publish_signer.verify_caption_lane_release_authorization",
            return_value={"status": "caption_lane_queue_integration_authorization_verified",
                          "candidate_id": "candidate-1"})
        platform = patch(
            "astra_v2.caption_lane_publish_signer.verify_caption_lane_platform_preflight",
            return_value={"status": "caption_lane_platform_preflight_verified_read_only",
                          "candidate_id": "candidate-1", "channel_id": CHANNEL,
                          "candidate_sha256": "a" * 64, "video_sha256": "b" * 64,
                          "captions_sha256": "c" * 64,
                          "evidence_expires_at": (NOW + timedelta(seconds=40)).isoformat()})
        final = patch(
            "astra_v2.caption_lane_publish_signer.verify_caption_lane_publish_authorization",
            return_value={"status": "caption_lane_single_upload_authorization_verified"})
        return release, platform, final

    def test_signs_one_short_lived_authorization_and_self_verifies(self):
        p1, p2, p3 = self.patches()
        with p1, p2, p3:
            result = sign_caption_lane_publish_authorization(**self.kwargs)
        self.assertTrue(result["signature_verified"])
        self.assertTrue(result["one_public_upload_authorized"])
        self.assertFalse(result["automatic_retry_authorized"])
        self.assertFalse(result["published"])
        document = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(document["record"]["authorized_by"], "final-authorizer")
        self.assertEqual(
            document["record"]["expires_at"],
            (NOW + timedelta(seconds=40)).isoformat())

    def test_serial_mode_requires_jit_digest_in_verified_platform_receipt(self):
        p1, p2, p3 = self.patches()
        with p1, p2, p3, self.assertRaisesRegex(
                ValueError, "serial_jit_platform_receipt_binding_required"):
            sign_caption_lane_publish_authorization(
                **{**self.kwargs, "require_serial_jit_gate": True})
        self.assertFalse(self.output.exists())

    def test_serial_mode_carries_jit_digest_into_signed_authorization(self):
        digest = "f" * 64
        p1, _, p3 = self.patches()
        platform = patch(
            "astra_v2.caption_lane_publish_signer.verify_caption_lane_platform_preflight",
            return_value={"status": "caption_lane_platform_preflight_verified_read_only",
                          "candidate_id": "candidate-1", "channel_id": CHANNEL,
                          "candidate_sha256": "a" * 64, "video_sha256": "b" * 64,
                          "captions_sha256": "c" * 64,
                          "serial_jit_gate_sha256": digest,
                          "evidence_expires_at": (NOW + timedelta(seconds=40)).isoformat()})
        with p1, platform, p3:
            sign_caption_lane_publish_authorization(
                **{**self.kwargs, "require_serial_jit_gate": True})
        document = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(document["record"]["serial_jit_gate_sha256"], digest)

    def test_rejects_reused_reviewer_identity_without_writing(self):
        self.kwargs["authorized_by"] = "qa-reviewer"
        p1, p2, p3 = self.patches()
        with p1, p2, p3, self.assertRaisesRegex(ValueError, "must_be_independent"):
            sign_caption_lane_publish_authorization(**self.kwargs)
        self.assertFalse(self.output.exists())

    def test_rejects_untrusted_private_key(self):
        other = Ed25519PrivateKey.generate()
        self.private_path.write_bytes(other.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
        self.private_path.chmod(0o600)
        p1, p2, p3 = self.patches()
        with p1, p2, p3, self.assertRaisesRegex(ValueError, "not_trusted"):
            sign_caption_lane_publish_authorization(**self.kwargs)
        self.assertFalse(self.output.exists())

    def test_refuses_to_overwrite_existing_authorization(self):
        self.output.write_text("keep")
        p1, p2, p3 = self.patches()
        with p1, p2, p3, self.assertRaisesRegex(ValueError, "already_exists"):
            sign_caption_lane_publish_authorization(**self.kwargs)
        self.assertEqual(self.output.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
