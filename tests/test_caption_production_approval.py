"""Tests for the offline fourth-person caption production approval."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_production_approval import (
    _caption_qa_summary, sign_caption_production_approval, verify_caption_production_approval,
)


class FakePrivateKey:
    def sign(self, data):
        return b"x" * 64


class FakePublicKey:
    def verify(self, signature, data):
        if signature != b"x" * 64:
            raise ValueError("bad signature")


class CaptionProductionApprovalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.qa_tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.candidate = {
            "content_id": "caption-prod-test", "title": "A useful short",
            "approved": False, "production_ready": False, "published": False,
            "performance_scenes": [{"scene_id": "scene-1", "speech": "A useful spoken line."}],
        }
        self.packet = {
            "packet_type": "caption_short_production_review",
            "production_approval": False, "production_ready": False,
            "publisher_eligible": False,
            "caption_duration_profile": "legacy_review_28_40_v1",
        }
        self.editorial = {"editorial_reviewer_id": "editor-01"}
        self.editorial_doc = {"record": self.editorial, "signature_ed25519": "sig"}
        for name, data in (
            ("candidate.json", self.candidate),
            ("production-review-packet.json", self.packet),
            ("editorial-decision.json", self.editorial_doc),
        ):
            (self.root / name).write_text(json.dumps(data))
        (self.root / "rayvan-short.mp4").write_bytes(b"mp4 sample")
        (self.root / "rayvan-short.captions.json").write_text(json.dumps({
            "scene_caption_coverage_complete": True,
            "scene_caption_coverage": [{
                "scene_index": 1, "scene_id": "scene-1", "expected_words": 4,
                "captioned_words": 4, "coverage_complete": True,
            }],
            "captions": [{
                "scene_index": 1, "scene_id": "scene-1", "caption": "A useful spoken line.",
            }],
        }))
        self.review = {
            "candidate_id": self.candidate["content_id"],
            "candidate_sha256": hashlib.sha256(_canonical(self.candidate)).hexdigest(),
            "video_sha256": "video-digest", "captions_sha256": "captions-digest",
            "reviewer_id": "video-01",
            "caption_duration_profile": "legacy_review_28_40_v1",
            "caption_count": 3,
            "captioned_words": 14,
            "burned_in_caption_evidence": True,
            "caption_coverage_complete": True,
            "scene_coverage_complete": True,
        }
        self.qa_record = {
            "content_id": self.review["candidate_id"], "reviewer": "qa-01",
            "scene_coverage_complete": True, "scene_count": 1,
        }
        self.qa_path = Path(self.qa_tmp.name) / "qa.json"
        self.qa_registry_record = {"schema": "astra.qa.registry.v1", "reviews": [self.qa_record]}
        self.qa_path.write_text(json.dumps(self.qa_registry_record))
        self.qa_signature_patcher = patch(
            "astra_v2.caption_production_approval.verify_signed_qa_registry",
            return_value=self.qa_registry_record,
        )
        self.qa_signature_patcher.start()
        self.receipt = {
            "schema": "astra.caption.admission.v1",
            "admission_status": "eligible_for_production_adapter_review",
            "candidate_id": self.review["candidate_id"],
            "candidate_sha256": self.review["candidate_sha256"],
            "video_sha256": self.review["video_sha256"],
            "captions_sha256": self.review["captions_sha256"],
            "caption_duration_profile": "legacy_review_28_40_v1",
            "editorial_packet_sha256": hashlib.sha256(_canonical(self.packet)).hexdigest(),
            "editorial_approval_digest": hashlib.sha256(_canonical(self.editorial)).hexdigest(),
            "editorial_decision_sha256": hashlib.sha256(_canonical(self.editorial_doc)).hexdigest(),
            "independent_video_reviewer": "video-01", "editorial_reviewer": "editor-01",
            "av_qa_digest": "qa-digest",
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "published": False, "queue_written": False,
        }
        (self.root / "caption-admission-receipt.json").write_text(json.dumps(self.receipt))
        self.preview = {
            "schema": "astra.caption.adapter_preview.v1",
            "candidate_id": self.review["candidate_id"],
            "candidate_sha256": self.review["candidate_sha256"],
            "video_sha256": self.review["video_sha256"],
            "captions_sha256": self.review["captions_sha256"],
            "caption_duration_profile": "legacy_review_28_40_v1",
            "qa_digest": "qa-digest",
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "queue_written": False, "published": False,
        }
        (self.root / "caption-adapter-preview.json").write_text(json.dumps(self.preview))
        self.checklist = {
            "candidate_and_metadata_rechecked": True,
            "video_and_caption_render_rechecked": True,
            "facts_sources_and_rights_rechecked": True,
            "audience_policy_and_brand_suitability_rechecked": True,
            "duplicate_and_publication_history_reviewed": True,
            "upload_limits_and_schedule_reviewed": True,
        }

    def tearDown(self):
        self.qa_signature_patcher.stop()
        self.tmp.cleanup()
        self.qa_tmp.cleanup()

    def _sign(self, reviewer="production-01", checklist=None, qa_path=None):
        return sign_caption_production_approval(
            bundle_dir=self.root, independent_public_key="video-key",
            editorial_public_key="editor-key", qa_registry_path=qa_path or self.qa_path,
            qa_public_key="trusted-qa-key",
            production_private_key="private.pem", production_public_key="public.b64",
            production_reviewer_id=reviewer,
            checklist=self.checklist if checklist is None else checklist,
        )

    def test_scene_sidecar_alone_does_not_satisfy_independent_av_qa(self):
        sidecar = json.loads((self.root / "rayvan-short.captions.json").read_text())
        summary = _caption_qa_summary(self.review, self.candidate, sidecar, {})
        self.assertFalse(summary["scene_coverage_complete"])
        self.assertEqual(summary["scene_coverage_scope"], "source_scene_text_mapping_only")
        self.assertEqual(summary["scene_count"], 1)

    def test_boolean_scene_count_is_not_accepted_as_integer_attestation(self):
        sidecar = json.loads((self.root / "rayvan-short.captions.json").read_text())
        qa_record = {"scene_coverage_complete": True, "scene_count": True}
        summary = _caption_qa_summary(self.review, self.candidate, sidecar, qa_record)
        self.assertFalse(summary["scene_coverage_complete"])

    @patch("cryptography.hazmat.primitives.asymmetric.ed25519.Ed25519PublicKey.from_public_bytes",
           return_value=FakePublicKey())
    @patch("astra_v2.caption_production_approval.verify_qa_claim")
    @patch("astra_v2.caption_production_approval.qa_evidence_digest", return_value="qa-digest")
    @patch("astra_v2.caption_production_approval.verify_caption_editorial_approval",
           return_value={"verified": True})
    @patch("astra_v2.caption_production_approval.verify_review_bundle")
    @patch("astra_v2.caption_production_approval._load_private_key",
           return_value=(FakePrivateKey(), "trusted-public"))
    def test_creates_fourth_person_signed_receipt_without_promoting(
            self, key_loader, review_verify, editorial_verify, qa_digest, qa_verify, public_key):
        review_verify.return_value = self.review
        result = self._sign()
        self.assertEqual(result["status"], "production_approval_signed_for_integration_review")
        self.assertFalse(result["production_approved"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["queue_written"])
        self.assertFalse(result["published"])
        signed = json.loads((self.root / "production-approval.json").read_text())
        record = signed["record"]
        self.assertEqual(record["production_reviewer_id"], "production-01")
        self.assertEqual(record["caption_duration_profile"], "legacy_review_28_40_v1")
        self.assertEqual(record["video_reviewer_id"], "video-01")
        self.assertEqual(record["editorial_reviewer_id"], "editor-01")
        self.assertEqual(record["av_qa_reviewer_id"], "qa-01")
        verified = verify_caption_production_approval(
            bundle_dir=self.root, independent_public_key="video-key",
            editorial_public_key="editor-key", qa_registry_path=self.qa_path,
            qa_public_key="trusted-qa-key",
            production_public_key=__import__("base64").b64encode(b"p" * 32).decode("ascii"),
        )
        self.assertTrue(verified["verified"])
        self.assertEqual(verified["caption_duration_profile"], "legacy_review_28_40_v1")
        self.assertEqual(verified["caption_qa"], {
            "status": "pass",
            "burned_in": True,
            "coverage_scope": "whole_video_caption_track",
            "caption_coverage_complete": True,
            "scene_coverage_complete": True,
            "scene_coverage_scope": "source_scene_text_mapping_only",
            "scene_count": 1,
            "caption_phrases": 3,
            "covered_words": 14,
            "failures": [],
            "evidence": "signed_caption_sidecar_plus_independent_full_video_and_av_qa",
        })
        self.assertFalse(verified["production_ready"])
        self.assertFalse(verified["publisher_eligible"])
        qa_verify.assert_called()

    @patch("astra_v2.caption_production_approval.verify_qa_claim")
    @patch("astra_v2.caption_production_approval.qa_evidence_digest", return_value="qa-digest")
    @patch("astra_v2.caption_production_approval.verify_caption_editorial_approval",
           return_value={"verified": True})
    @patch("astra_v2.caption_production_approval.verify_review_bundle")
    def test_rejects_production_reviewer_collision(self, review_verify, editorial_verify,
                                                    qa_digest, qa_verify):
        review_verify.return_value = self.review
        with self.assertRaisesRegex(ValueError, "production_reviewer_must_be_independent"):
            self._sign(reviewer="EDITOR-01")
        # Reviewer-role collision is rejected before the expensive QA evidence verifier.
        qa_verify.assert_not_called()

    @patch("astra_v2.caption_production_approval.verify_qa_claim")
    @patch("astra_v2.caption_production_approval.qa_evidence_digest", return_value="qa-digest")
    @patch("astra_v2.caption_production_approval.verify_caption_editorial_approval",
           return_value={"verified": True})
    @patch("astra_v2.caption_production_approval.verify_review_bundle")
    def test_rejects_incomplete_production_checklist(self, review_verify, editorial_verify,
                                                      qa_digest, qa_verify):
        review_verify.return_value = self.review
        checklist = dict(self.checklist)
        checklist["upload_limits_and_schedule_reviewed"] = False
        with self.assertRaisesRegex(ValueError, "production_checklist_incomplete"):
            self._sign(checklist=checklist)
        qa_verify.assert_called_once()

    @patch("astra_v2.caption_production_approval.verify_qa_claim")
    @patch("astra_v2.caption_production_approval.qa_evidence_digest", return_value="qa-digest")
    @patch("astra_v2.caption_production_approval.verify_caption_editorial_approval",
           return_value={"verified": True})
    @patch("astra_v2.caption_production_approval.verify_review_bundle")
    def test_rejects_qa_registry_inside_bundle(self, review_verify, editorial_verify,
                                               qa_digest, qa_verify):
        review_verify.return_value = self.review
        inside = self.root / "producer-qa.json"
        inside.write_text(self.qa_path.read_text())
        with self.assertRaisesRegex(ValueError, "must_be_outside_bundle"):
            self._sign(qa_path=inside)
        qa_verify.assert_not_called()


if __name__ == "__main__":
    unittest.main()
