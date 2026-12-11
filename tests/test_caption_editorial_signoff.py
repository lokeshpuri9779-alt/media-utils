"""Tests for the separate second-person editorial signoff gate."""
import base64
import json
import os
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_production_review_packet import build_production_review_packet
from astra_v2.caption_editorial_signoff import (
    sign_caption_editorial_approval, verify_caption_editorial_approval,
)
from test_caption_production_review_packet import CaptionProductionReviewPacketTests


class CaptionEditorialSignoffTests(CaptionProductionReviewPacketTests):
    def setUp(self):
        super().setUp()
        build_production_review_packet(self.root, self.public)
        self.editor_private = Ed25519PrivateKey.generate()
        self.editor_private_path = self.root / "editor.pem"
        self.editor_private_path.write_bytes(self.editor_private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
        if os.name == "posix":
            self.editor_private_path.chmod(0o600)
        self.editor_public_path = self.root / "editor.pub"
        self.editor_public = base64.b64encode(
            self.editor_private.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        self.editor_public_path.write_text(self.editor_public, encoding="ascii")
        self.checklist = {
            "content_accuracy": True,
            "claim_and_source_verification": "not_applicable",
            "title_and_description": True,
            "audience_and_policy_suitability": True,
            "audio_and_caption_readability": True,
            "rights_and_originality": True,
        }

    def _sign(self, reviewer="editor-reviewer"):
        return sign_caption_editorial_approval(
            bundle_dir=self.root,
            independent_public_key=self.public,
            editorial_private_key=self.editor_private_path,
            editorial_public_key=self.editor_public_path,
            reviewer_id=reviewer,
            checklist=self.checklist,
        )

    def test_distinct_editorial_signoff_is_verified_but_not_production_approval(self):
        result = self._sign()
        self.assertEqual(result["status"], "editorial_review_signed")
        self.assertTrue(result["editorial_approval_recorded"])
        self.assertFalse(result["production_approval"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["published"])
        verified = verify_caption_editorial_approval(
            self.root, self.public, self.editor_public)
        self.assertTrue(verified["verified"])
        self.assertFalse(verified["production_ready"])

    def test_same_person_cannot_sign_both_stages(self):
        with self.assertRaisesRegex(ValueError, "must_be_independent"):
            self._sign("independent-reviewer")

    def test_incomplete_checklist_cannot_sign(self):
        self.checklist["content_accuracy"] = False
        with self.assertRaisesRegex(ValueError, "checklist_incomplete"):
            self._sign()

    def test_packet_tampering_invalidates_editorial_signature(self):
        self._sign()
        packet_path = self.root / "production-review-packet.json"
        packet = json.loads(packet_path.read_text())
        packet["title"] = "Changed after editorial approval"
        packet_path.write_text(json.dumps(packet), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "evidence_hash_mismatch"):
            verify_caption_editorial_approval(self.root, self.public, self.editor_public)

    def test_wrong_editorial_public_key_rejected(self):
        self._sign()
        wrong = Ed25519PrivateKey.generate().public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        with self.assertRaisesRegex(ValueError, "signature_invalid"):
            verify_caption_editorial_approval(
                self.root, self.public, base64.b64encode(wrong).decode())

    def test_existing_editorial_decision_never_overwritten(self):
        target = self.root / "editorial-decision.json"
        target.write_text("keep-me", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "already_exists"):
            self._sign()
        self.assertEqual(target.read_text(), "keep-me")


if __name__ == "__main__":
    unittest.main()
