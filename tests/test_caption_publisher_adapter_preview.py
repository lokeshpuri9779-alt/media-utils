"""Tests for the caption publisher adapter preview; never publishable."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_publisher_adapter_preview import build_caption_adapter_preview


class CaptionPublisherAdapterPreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.qa_tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        candidate = {
            "content_id": "rayvan-caption-adapter-test",
            "title": "A small puzzle with a surprising answer",
            "content_type": "brain_puzzle",
            "approved": False, "production_ready": False, "published": False,
        }
        packet = {
            "candidate_id": candidate["content_id"],
            "production_approval": False, "production_ready": False,
            "publisher_eligible": False,
        }
        editorial = {"editorial_reviewer_id": "editor-01", "decision": "approve"}
        editorial_doc = {"record": editorial, "signature_ed25519": "signature"}
        self.editorial = editorial
        self.editorial_doc = editorial_doc
        for name, value in (("candidate.json", candidate),
                            ("production-review-packet.json", packet),
                            ("editorial-decision.json", editorial_doc)):
            (self.root / name).write_text(json.dumps(value), encoding="utf-8")
        (self.root / "rayvan-short.mp4").write_bytes(b"video bytes")
        (self.root / "rayvan-short.captions.json").write_text('{"captions":[1]}')
        self.caption_qa = {
            "status": "pass", "burned_in": True, "scene_count": 1,
            "covered_scenes": 1, "caption_phrases": 1,
            "covered_words": 2, "failures": [],
        }
        self.review = {
            "caption_qa": self.caption_qa,
            "candidate_id": candidate["content_id"],
            "candidate_sha256": hashlib.sha256(_canonical(candidate)).hexdigest(),
            "video_sha256": "video-hash",
            "captions_sha256": "caption-hash",
            "reviewer_id": "video-reviewer",
        }
        self.qa = {"content_id": candidate["content_id"], "reviewer": "qa-reviewer"}
        self.qa_path = Path(self.qa_tmp.name) / "qa-registry.json"
        self.qa_path.write_text(json.dumps({
            "schema": "astra.qa.registry.v1", "reviews": [self.qa],
        }), encoding="utf-8")
        self.receipt = {
            "schema": "astra.caption.admission.v1",
            "candidate_id": candidate["content_id"],
            "candidate_sha256": self.review["candidate_sha256"],
            "video_sha256": self.review["video_sha256"],
            "captions_sha256": self.review["captions_sha256"],
            "editorial_packet_sha256": hashlib.sha256(_canonical(packet)).hexdigest(),
            "editorial_approval_digest": hashlib.sha256(_canonical(editorial)).hexdigest(),
            "editorial_decision_sha256": hashlib.sha256(_canonical(editorial_doc)).hexdigest(),
            "independent_video_reviewer": "video-reviewer",
            "editorial_reviewer": "editor-01",
            "av_qa_digest": "qa-hash",
            "admission_status": "eligible_for_production_adapter_review",
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "published": False, "queue_written": False,
        }
        self.receipt_path = self.root / "caption-admission-receipt.json"
        self.receipt_path.write_text(json.dumps(self.receipt), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()
        self.qa_tmp.cleanup()

    def _build(self, qa_path=None):
        return build_caption_adapter_preview(
            self.root, "independent-key", "editorial-key", qa_path or self.qa_path,
        )

    @patch("astra_v2.caption_publisher_adapter_preview.verify_qa_claim")
    @patch("astra_v2.caption_publisher_adapter_preview.qa_evidence_digest", return_value="qa-hash")
    @patch("astra_v2.caption_publisher_adapter_preview.verify_caption_editorial_approval",
           return_value={"verified": True})
    @patch("astra_v2.caption_publisher_adapter_preview.verify_review_bundle")
    def test_creates_non_publishable_mapping_preview(self, review_verify, editorial_verify,
                                                      qa_digest, qa_verify):
        review_verify.return_value = self.review
        result = self._build()
        self.assertEqual(result["status"], "adapter_preview_created_not_publishable")
        self.assertFalse(result["production_approved"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["queue_written"])
        self.assertFalse(result["published"])
        preview = json.loads((self.root / "caption-adapter-preview.json").read_text())
        self.assertEqual(preview["target_renderer"], "caption_only")
        self.assertEqual(preview["av_qa_reviewer"], "qa-reviewer")
        self.assertEqual(preview["proposed_field_mapping"]["format"], "short")
        self.assertEqual(preview["proposed_field_mapping"]["caption_qa"], self.caption_qa)
        self.assertIn("separate_explicit_production_approval_required", preview["blockers"])
        qa_verify.assert_called_once()

    @patch("astra_v2.caption_publisher_adapter_preview.verify_qa_claim")
    @patch("astra_v2.caption_publisher_adapter_preview.qa_evidence_digest", return_value="qa-hash")
    @patch("astra_v2.caption_publisher_adapter_preview.verify_caption_editorial_approval",
           return_value={"verified": True})
    @patch("astra_v2.caption_publisher_adapter_preview.verify_review_bundle")
    def test_rejects_tampered_receipt_hash(self, review_verify, editorial_verify,
                                           qa_digest, qa_verify):
        review_verify.return_value = self.review
        self.receipt["video_sha256"] = "tampered"
        self.receipt_path.write_text(json.dumps(self.receipt))
        with self.assertRaisesRegex(ValueError, "receipt_evidence_mismatch"):
            self._build()
        qa_verify.assert_not_called()

    @patch("astra_v2.caption_publisher_adapter_preview.verify_qa_claim")
    @patch("astra_v2.caption_publisher_adapter_preview.qa_evidence_digest", return_value="qa-hash")
    @patch("astra_v2.caption_publisher_adapter_preview.verify_caption_editorial_approval",
           return_value={"verified": True})
    @patch("astra_v2.caption_publisher_adapter_preview.verify_review_bundle")
    def test_rejects_receipt_with_publishable_flag(self, review_verify, editorial_verify,
                                                   qa_digest, qa_verify):
        review_verify.return_value = self.review
        self.receipt["publisher_eligible"] = True
        self.receipt_path.write_text(json.dumps(self.receipt))
        with self.assertRaisesRegex(ValueError, "must_remain_non_publishable"):
            self._build()
        qa_verify.assert_not_called()

    @patch("astra_v2.caption_publisher_adapter_preview.verify_qa_claim")
    @patch("astra_v2.caption_publisher_adapter_preview.qa_evidence_digest", return_value="qa-hash")
    @patch("astra_v2.caption_publisher_adapter_preview.verify_caption_editorial_approval",
           return_value={"verified": True})
    @patch("astra_v2.caption_publisher_adapter_preview.verify_review_bundle")
    def test_requires_distinct_qa_reviewer(self, review_verify, editorial_verify,
                                           qa_digest, qa_verify):
        review_verify.return_value = self.review
        self.qa["reviewer"] = "EDITOR-01"
        self.qa_path.write_text(json.dumps({
            "schema": "astra.qa.registry.v1", "reviews": [self.qa],
        }))
        with self.assertRaisesRegex(ValueError, "must_be_independent"):
            self._build()
        qa_verify.assert_not_called()

    @patch("astra_v2.caption_publisher_adapter_preview.verify_qa_claim")
    @patch("astra_v2.caption_publisher_adapter_preview.qa_evidence_digest", return_value="qa-hash")
    @patch("astra_v2.caption_publisher_adapter_preview.verify_caption_editorial_approval",
           return_value={"verified": True})
    @patch("astra_v2.caption_publisher_adapter_preview.verify_review_bundle")
    def test_refuses_to_overwrite_preview(self, review_verify, editorial_verify,
                                          qa_digest, qa_verify):
        review_verify.return_value = self.review
        target = self.root / "caption-adapter-preview.json"
        target.write_text("keep-me")
        with self.assertRaises(FileExistsError):
            self._build()
        self.assertEqual(target.read_text(), "keep-me")

    @patch("astra_v2.caption_publisher_adapter_preview.verify_qa_claim")
    @patch("astra_v2.caption_publisher_adapter_preview.qa_evidence_digest", return_value="qa-hash")
    @patch("astra_v2.caption_publisher_adapter_preview.verify_caption_editorial_approval",
           return_value={"verified": True})
    @patch("astra_v2.caption_publisher_adapter_preview.verify_review_bundle")
    def test_rejects_case_insensitive_editorial_video_reviewer_collision(
            self, review_verify, editorial_verify, qa_digest, qa_verify):
        review_verify.return_value = self.review
        changed = dict(self.editorial, editorial_reviewer_id=" VIDEO-REVIEWER ")
        document = {"record": changed, "signature_ed25519": "signature"}
        (self.root / "editorial-decision.json").write_text(json.dumps(document))
        self.receipt["editorial_reviewer"] = changed["editorial_reviewer_id"]
        self.receipt["editorial_approval_digest"] = hashlib.sha256(
            _canonical(changed)).hexdigest()
        self.receipt["editorial_decision_sha256"] = hashlib.sha256(
            _canonical(document)).hexdigest()
        self.receipt_path.write_text(json.dumps(self.receipt))
        with self.assertRaisesRegex(ValueError, "editorial_reviewer_must_be_independent"):
            self._build()
        qa_verify.assert_not_called()

    @patch("astra_v2.caption_publisher_adapter_preview.verify_qa_claim")
    @patch("astra_v2.caption_publisher_adapter_preview.qa_evidence_digest", return_value="qa-hash")
    @patch("astra_v2.caption_publisher_adapter_preview.verify_caption_editorial_approval",
           return_value={"verified": True})
    @patch("astra_v2.caption_publisher_adapter_preview.verify_review_bundle")
    def test_rejects_wrong_admission_receipt_schema(self, review_verify, editorial_verify,
                                                    qa_digest, qa_verify):
        review_verify.return_value = self.review
        self.receipt["schema"] = "astra.caption.admission.unknown"
        self.receipt_path.write_text(json.dumps(self.receipt))
        with self.assertRaisesRegex(ValueError, "receipt_schema_invalid"):
            self._build()
        qa_verify.assert_not_called()

    @patch("astra_v2.caption_publisher_adapter_preview.verify_qa_claim")
    @patch("astra_v2.caption_publisher_adapter_preview.qa_evidence_digest", return_value="qa-hash")
    @patch("astra_v2.caption_publisher_adapter_preview.verify_caption_editorial_approval",
           return_value={"verified": True})
    @patch("astra_v2.caption_publisher_adapter_preview.verify_review_bundle")
    def test_rejects_qa_registry_inside_review_bundle(self, review_verify, editorial_verify,
                                                       qa_digest, qa_verify):
        review_verify.return_value = self.review
        inside = self.root / "producer-controlled-qa-registry.json"
        inside.write_text(json.dumps({
            "schema": "astra.qa.registry.v1", "reviews": [self.qa],
        }))
        with self.assertRaisesRegex(ValueError, "must_be_outside_bundle"):
            self._build(inside)
        qa_verify.assert_not_called()


if __name__ == "__main__":
    unittest.main()
