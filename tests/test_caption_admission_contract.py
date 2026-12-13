"""Tests for dual-review caption admission; all outcomes remain non-publishing."""
import base64
from datetime import datetime, timezone
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_production_review_packet import build_production_review_packet
from astra_v2.caption_admission_contract import build_caption_admission_receipt
from astra_v2.warehouse_qa_evidence import qa_evidence_digest


class CaptionAdmissionContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.private = Ed25519PrivateKey.generate()
        self.public = base64.b64encode(self.private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        self.candidate = {
            "content_id": "rayvan-caption-admission-test",
            "title": "A small puzzle with a surprising answer",
            "content_type": "brain_puzzle",
            "research_sources": [],
            "approved": False, "production_ready": False, "published": False,
        }
        self._write("candidate.json", self.candidate)
        video = b"v" * 4096
        (self.root / "rayvan-short.mp4").write_bytes(video)
        captions = {"fps": 30, "duration_seconds": 30,
                    "burned_in": True, "overlay_method": "ffmpeg_video_overlay",
                    "caption_coverage_complete": True, "captioned_words": 3,
                    "captions": [{"caption": "A readable phrase", "start": 0, "end": 4}]}
        self._write("rayvan-short.captions.json", captions)
        video_hash = hashlib.sha256(video).hexdigest()
        captions_hash = hashlib.sha256(
            (self.root / "rayvan-short.captions.json").read_bytes()).hexdigest()
        candidate_hash = hashlib.sha256(_canonical(self.candidate)).hexdigest()
        self._write("rayvan-short.review.json", {
            "candidate_id": self.candidate["content_id"],
            "approved": False, "production_ready": False, "published": False,
            "video_sha256": video_hash,
            "render": {"quality_check": "passed", "published": False,
                       "resolution": "1080x1920", "caption_count": 1,
                       "duration_seconds": 30, "burned_in_captions": True,
                       "caption_coverage_complete": True},
        })
        signed = {
            "schema_version": 1, "candidate_id": self.candidate["content_id"],
            "candidate_sha256": candidate_hash, "video_sha256": video_hash,
            "captions_sha256": captions_hash, "reviewer_id": "video-reviewer",
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "decision": "approve", "complete_video_reviewed": True,
        }
        self._write("review-decision.json", {
            "record": signed,
            "signature_ed25519": base64.b64encode(self.private.sign(_canonical(signed))).decode(),
        })
        build_production_review_packet(self.root, self.public)
        self.packet = json.loads((self.root / "production-review-packet.json").read_text())
        self.video_hash = video_hash
        self.candidate_hash = candidate_hash
        self.editorial_private = Ed25519PrivateKey.generate()
        self.editorial_public = base64.b64encode(self.editorial_private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        checklist = {
            "content_accuracy": True,
            "claim_and_source_verification": "not_applicable",
            "title_and_description": True,
            "audience_and_policy_suitability": True,
            "audio_and_caption_readability": True,
            "rights_and_originality": True,
        }
        self.editorial = {
            "schema_version": 1,
            "candidate_id": self.candidate["content_id"],
            "production_review_packet_sha256": hashlib.sha256(
                (self.root / "production-review-packet.json").read_bytes()).hexdigest(),
            "candidate_sha256": candidate_hash,
            "video_sha256": video_hash,
            "captions_sha256": hashlib.sha256(
                (self.root / "rayvan-short.captions.json").read_bytes()).hexdigest(),
            "editorial_reviewer_id": "editor-01",
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "decision": "approve",
            "complete_editorial_review": True,
            "checklist": checklist,
        }
        self.editorial_document = {
            "record": self.editorial,
            "signature_ed25519": base64.b64encode(
                self.editorial_private.sign(_canonical(self.editorial))).decode(),
        }
        self._write("editorial-decision.json", self.editorial_document)
        self.approval_digest = hashlib.sha256(_canonical(self.editorial)).hexdigest()
        self.qa = {
            "schema": "astra.av.qa.v1",
            "content_id": self.candidate["content_id"],
            "decision": "approve", "reviewer": "qa-reviewer-02",
            "review_notes": "Full audiovisual quality checked.",
            "video_sha256": video_hash,
            "approval_digest": self.approval_digest,
        }
        self._write("qa-registry.json", {
            "schema": "astra.qa.registry.v1", "reviews": [self.qa],
        })

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, value):
        (self.root / name).write_text(json.dumps(value), encoding="utf-8")

    def _build(self):
        return build_caption_admission_receipt(
            self.root, self.public, self.editorial_public,
            self.root / "qa-registry.json",
        )

    @patch("astra_v2.caption_admission_contract.verify_qa_claim")
    def test_requires_both_reviews_and_creates_non_publishable_receipt(self, qa_verify):
        result = self._build()
        self.assertEqual(result["status"], "eligible_for_production_adapter_review")
        self.assertTrue(result["editorial_review_verified"])
        self.assertTrue(result["av_qa_verified"])
        self.assertFalse(result["production_approved"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["published"])
        self.assertFalse(result["queue_written"])
        qa_verify.assert_called_once()
        receipt = json.loads((self.root / "caption-admission-receipt.json").read_text())
        self.assertEqual(receipt["schema"], "astra.caption.admission.v1")
        self.assertEqual(receipt["caption_duration_profile"], "legacy_review_28_40_v1")
        self.assertFalse(receipt["publisher_eligible"])

    @patch("astra_v2.caption_admission_contract.verify_qa_claim")
    def test_rejects_missing_editorial_approval(self, qa_verify):
        changed = dict(self.editorial, decision="pending")
        self._write("editorial-decision.json", {
            "record": changed,
            "signature_ed25519": self.editorial_document["signature_ed25519"],
        })
        with self.assertRaisesRegex(ValueError, "not_approved"):
            self._build()
        qa_verify.assert_not_called()

    @patch("astra_v2.caption_admission_contract.verify_qa_claim")
    def test_rejects_editorial_packet_tampering(self, qa_verify):
        changed = dict(self.packet, title="Changed after editorial review")
        self._write("production-review-packet.json", changed)
        with self.assertRaisesRegex(ValueError, "editorial_evidence_hash_mismatch"):
            self._build()
        qa_verify.assert_not_called()

    @patch("astra_v2.caption_admission_contract.verify_qa_claim")
    def test_rejects_tampered_editorial_signature(self, qa_verify):
        changed = dict(self.editorial_document)
        changed["signature_ed25519"] = base64.b64encode(b"x" * 64).decode()
        self._write("editorial-decision.json", changed)
        with self.assertRaisesRegex(ValueError, "editorial_signature_invalid"):
            self._build()
        qa_verify.assert_not_called()

    @patch("astra_v2.caption_admission_contract.verify_qa_claim")
    def test_rejects_missing_qa_review(self, qa_verify):
        self._write("qa-registry.json", {
            "schema": "astra.qa.registry.v1", "reviews": [],
        })
        with self.assertRaisesRegex(ValueError, "qa_review_missing"):
            self._build()
        qa_verify.assert_not_called()

    @patch("astra_v2.caption_admission_contract.verify_qa_claim")
    def test_rejects_qa_failure(self, qa_verify):
        qa_verify.side_effect = ValueError("qa_attestation_digest_mismatch")
        with self.assertRaisesRegex(ValueError, "qa_attestation_digest_mismatch"):
            self._build()
        self.assertFalse((self.root / "caption-admission-receipt.json").exists())

    @patch("astra_v2.caption_admission_contract.verify_qa_claim")
    def test_rejects_qa_reviewer_same_as_video_reviewer(self, qa_verify):
        changed = dict(self.qa, reviewer=" Video-Reviewer ")
        self._write("qa-registry.json", {
            "schema": "astra.qa.registry.v1", "reviews": [changed],
        })
        with self.assertRaisesRegex(ValueError, "must_be_independent"):
            self._build()
        qa_verify.assert_not_called()

    @patch("astra_v2.caption_admission_contract.verify_qa_claim")
    def test_rejects_qa_reviewer_same_as_editorial_reviewer(self, qa_verify):
        changed = dict(self.qa, reviewer="EDITOR-01")
        self._write("qa-registry.json", {
            "schema": "astra.qa.registry.v1", "reviews": [changed],
        })
        with self.assertRaisesRegex(ValueError, "must_be_independent"):
            self._build()
        qa_verify.assert_not_called()

    @patch("astra_v2.caption_admission_contract.verify_qa_claim")
    def test_refuses_to_overwrite_receipt(self, qa_verify):
        target = self.root / "caption-admission-receipt.json"
        target.write_text("keep-me")
        with self.assertRaises(FileExistsError):
            self._build()
        self.assertEqual(target.read_text(), "keep-me")


if __name__ == "__main__":
    unittest.main()
