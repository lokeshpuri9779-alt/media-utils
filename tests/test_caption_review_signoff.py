"""Tests for offline caption-review signing; signing never approves publication."""
import base64
import json
import os
import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_handoff_contract import verify_review_bundle
from astra_v2.caption_review_signoff import sign_caption_review


class CaptionReviewSignoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        self.private = Ed25519PrivateKey.generate()
        self._write_keypair(self.private, "reviewer")
        self.candidate = {
            "content_id": "rayvan-caption-signoff-test",
            "title": "Caption signoff test",
            "approved": False, "production_ready": False, "published": False,
        }
        self._write("candidate.json", self.candidate)
        caption_qa = {
            "status": "pass", "burned_in": True, "scene_count": 1,
            "covered_scenes": 1, "caption_phrases": 1,
            "covered_words": 3, "failures": [],
        }
        self._write("rayvan-short.captions.json", {
            "schema_version": 1, "fps": 30, "duration_seconds": 55,
            "captions": [{"caption": "A readable phrase", "start": 0, "end": 4}],
            "caption_qa": caption_qa,
        })
        (self.bundle / "rayvan-short.mp4").write_bytes(b"v" * 4096)
        self._write("rayvan-short.review.json", {
            "candidate_id": self.candidate["content_id"],
            "approved": False, "production_ready": False, "published": False,
            "video_sha256": __import__("hashlib").sha256(b"v" * 4096).hexdigest(),
            "render": {"quality_check": "passed", "published": False,
                       "resolution": "1080x1920", "caption_count": 1,
                       "duration_seconds": 55, "caption_qa": caption_qa},
        })

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, value):
        (self.bundle / name).write_text(json.dumps(value), encoding="utf-8")

    def _write_keypair(self, private, prefix):
        private_path = self.root / f"{prefix}.pem"
        private_path.write_bytes(private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
        if os.name == "posix":
            private_path.chmod(0o600)
        public = base64.b64encode(private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        public_path = self.root / f"{prefix}.pub"
        public_path.write_text(public, encoding="ascii")
        return private_path, public_path

    def test_signs_exact_bundle_but_never_approves_or_publishes(self):
        private, public = self._write_keypair(self.private, "trusted")
        result = sign_caption_review(
            bundle_dir=self.bundle, private_key_path=private,
            trusted_public_key_path=public, reviewer_id="independent-reviewer",
            confirm_full_video=True)
        self.assertTrue(result["signature_verified"])
        self.assertTrue(result["eligible_for_production_review"])
        self.assertFalse(result["production_approved"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["published"])
        verified = verify_review_bundle(self.bundle, public.read_text())
        self.assertEqual(verified["status"],
                         "authenticated_review_verified_not_production_approved")

    def test_requires_explicit_full_video_confirmation(self):
        private, public = self._write_keypair(self.private, "trusted")
        with self.assertRaisesRegex(ValueError, "explicit_full_video"):
            sign_caption_review(bundle_dir=self.bundle, private_key_path=private,
                trusted_public_key_path=public, reviewer_id="reviewer",
                confirm_full_video=False)
        self.assertFalse((self.bundle / "review-decision.json").exists())

    def test_wrong_trusted_key_rejected(self):
        private, _ = self._write_keypair(self.private, "signer")
        _, wrong_public = self._write_keypair(Ed25519PrivateKey.generate(), "wrong")
        with self.assertRaisesRegex(ValueError, "invalid_or_untrusted"):
            sign_caption_review(bundle_dir=self.bundle, private_key_path=private,
                trusted_public_key_path=wrong_public, reviewer_id="reviewer",
                confirm_full_video=True)

    def test_existing_review_is_never_overwritten(self):
        private, public = self._write_keypair(self.private, "trusted")
        target = self.bundle / "review-decision.json"
        target.write_text("keep-me", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "already_exists"):
            sign_caption_review(bundle_dir=self.bundle, private_key_path=private,
                trusted_public_key_path=public, reviewer_id="reviewer",
                confirm_full_video=True)
        self.assertEqual(target.read_text(), "keep-me")

    def test_unapproved_flags_are_mandatory(self):
        private, public = self._write_keypair(self.private, "trusted")
        self.candidate["production_ready"] = True
        self._write("candidate.json", self.candidate)
        with self.assertRaisesRegex(ValueError, "unapproved"):
            sign_caption_review(bundle_dir=self.bundle, private_key_path=private,
                trusted_public_key_path=public, reviewer_id="reviewer",
                confirm_full_video=True)


if __name__ == "__main__":
    unittest.main()
