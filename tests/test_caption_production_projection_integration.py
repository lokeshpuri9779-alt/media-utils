"""Real signed-bundle integration from review through read-only publisher projection."""
import base64
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_production_review_packet import build_production_review_packet
from astra_v2.caption_editorial_signoff import sign_caption_editorial_approval
from astra_v2.caption_admission_contract import build_caption_admission_receipt
from astra_v2.caption_production_approval import sign_caption_production_approval
from astra_v2.caption_publisher_candidate_projection import build_caption_publisher_candidate_projection
from astra_v2.warehouse_qa_evidence import qa_evidence_digest, sign_qa_registry


def _keypair(root, stem):
    private = Ed25519PrivateKey.generate()
    private_path = root / (stem + ".pem")
    private_path.write_bytes(private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()))
    if os.name == "posix":
        private_path.chmod(0o600)
    public = base64.b64encode(private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode("ascii")
    public_path = root / (stem + ".pub")
    public_path.write_text(public, encoding="ascii")
    return private_path, public_path, public, private


class CaptionProductionProjectionIntegrationTests(unittest.TestCase):
    def test_real_signed_review_and_production_receipts_reach_nonpublishable_projection(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as qa_directory:
            root, qa_root = Path(directory), Path(qa_directory)
            _, _, independent_public, independent_private = _keypair(root, "independent")
            editorial_private_path, editorial_public_path, editorial_public, _ = _keypair(root, "editorial")
            production_private_path, production_public_path, production_public, _ = _keypair(root, "production")
            qa_private_path, _, qa_public, _ = _keypair(qa_root, "qa-custodian")

            candidate = {
                "content_id": "caption-e2e-001",
                "title": "A short science explanation",
                "content_type": "brain_puzzle",
                "premise": "A concise explanation of a familiar scientific effect with a clear example.",
                "question": "Would you have expected this result?",
                "research_sources": [],
                "approved": False, "production_ready": False, "published": False,
            }
            (root / "candidate.json").write_text(json.dumps(candidate), encoding="utf-8")
            video = b"v" * 4096
            (root / "rayvan-short.mp4").write_bytes(video)
            captions = {
                "fps": 30, "duration_seconds": 30, "burned_in": True,
                "overlay_method": "ffmpeg_video_overlay",
                "caption_coverage_complete": True, "captioned_words": 4,
                "captions": [{"caption": "A readable caption phrase", "start": 0, "end": 4}],
            }
            captions_path = root / "rayvan-short.captions.json"
            captions_path.write_text(json.dumps(captions), encoding="utf-8")
            video_hash = hashlib.sha256(video).hexdigest()
            captions_hash = hashlib.sha256(captions_path.read_bytes()).hexdigest()
            candidate_hash = hashlib.sha256(_canonical(candidate)).hexdigest()
            review_record = {
                "schema_version": 1, "candidate_id": candidate["content_id"],
                "candidate_sha256": candidate_hash, "video_sha256": video_hash,
                "captions_sha256": captions_hash, "reviewer_id": "video-reviewer-01",
                "reviewed_at": "2026-12-18T00:00:00+00:00",
                "decision": "approve", "complete_video_reviewed": True,
            }
            (root / "review-decision.json").write_text(json.dumps({
                "record": review_record,
                "signature_ed25519": base64.b64encode(
                    independent_private.sign(_canonical(review_record))).decode("ascii"),
            }), encoding="utf-8")
            (root / "rayvan-short.review.json").write_text(json.dumps({
                "candidate_id": candidate["content_id"],
                "approved": False, "production_ready": False, "published": False,
                "video_sha256": video_hash,
                "render": {"quality_check": "passed", "published": False,
                           "resolution": "1080x1920", "caption_count": 1,
                           "duration_seconds": 30, "burned_in_captions": True,
                           "caption_coverage_complete": True},
            }), encoding="utf-8")

            build_production_review_packet(root, independent_public)
            editorial_checklist = {
                "content_accuracy": True,
                "claim_and_source_verification": "not_applicable",
                "title_and_description": True,
                "audience_and_policy_suitability": True,
                "audio_and_caption_readability": True,
                "rights_and_originality": True,
            }
            sign_caption_editorial_approval(
                bundle_dir=root, independent_public_key=independent_public,
                editorial_private_key=editorial_private_path,
                editorial_public_key=editorial_public_path,
                reviewer_id="editor-reviewer-01", checklist=editorial_checklist)

            editorial_record = json.loads((root / "editorial-decision.json").read_text())["record"]
            approval_digest = hashlib.sha256(_canonical(editorial_record)).hexdigest()
            qa_record = {
                "schema": "astra.av.qa.v1", "content_id": candidate["content_id"],
                "decision": "approve", "reviewer": "av-qa-reviewer-01",
                "review_notes": "Independent full audiovisual review completed.",
                "video_sha256": video_hash, "approval_digest": approval_digest,
            }
            qa_registry_record = {"schema": "astra.qa.registry.v1", "reviews": [qa_record]}
            unsigned_qa_path = qa_root / "qa-unsigned.json"
            unsigned_qa_path.write_text(json.dumps(qa_registry_record), encoding="utf-8")
            signed_qa_path = qa_root / "qa-signed.json"
            signed_qa_path.write_text(json.dumps(
                sign_qa_registry(qa_registry_record, qa_private_path, qa_public)), encoding="utf-8")

            # The admission and production paths both execute the real hash,
            # signature and QA-claim validators. Only media decoding is isolated.
            with patch("astra_v2.creative.inspect_video"):
                admission = build_caption_admission_receipt(
                    root, independent_public, editorial_public, unsigned_qa_path)
                self.assertEqual(admission["status"], "eligible_for_production_adapter_review")

                qa_digest = qa_evidence_digest(qa_record)
                adapter_preview = {
                    "schema": "astra.caption.adapter_preview.v1",
                    "candidate_id": candidate["content_id"],
                    "candidate_sha256": candidate_hash,
                    "video_sha256": video_hash,
                    "captions_sha256": captions_hash,
                    "caption_duration_profile": "legacy_review_28_40_v1",
                    "qa_digest": qa_digest,
                    "production_approved": False, "production_ready": False,
                    "publisher_eligible": False, "queue_written": False, "published": False,
                }
                (root / "caption-adapter-preview.json").write_text(
                    json.dumps(adapter_preview), encoding="utf-8")
                production_checklist = {
                    "candidate_and_metadata_rechecked": True,
                    "video_and_caption_render_rechecked": True,
                    "facts_sources_and_rights_rechecked": True,
                    "audience_policy_and_brand_suitability_rechecked": True,
                    "duplicate_and_publication_history_reviewed": True,
                    "upload_limits_and_schedule_reviewed": True,
                }
                signed = sign_caption_production_approval(
                    bundle_dir=root, independent_public_key=independent_public,
                    editorial_public_key=editorial_public,
                    qa_registry_path=signed_qa_path, qa_public_key=qa_public,
                    production_private_key=production_private_path,
                    production_public_key=production_public_path,
                    production_reviewer_id="production-reviewer-01",
                    checklist=production_checklist)
                self.assertFalse(signed["production_ready"])

                projection = build_caption_publisher_candidate_projection(
                    bundle_dir=root, independent_public_key=independent_public,
                    editorial_public_key=editorial_public,
                    qa_registry_path=signed_qa_path, qa_public_key=qa_public,
                    production_public_key=production_public)
            self.assertEqual(projection["status"], "publisher_candidate_projection_created_not_publishable")
            self.assertEqual(projection["publication_rejection"], "not_production_ready")
            report = json.loads((root / "publisher-candidate-projection.json").read_text())
            self.assertEqual(report["publisher_candidate_projection"]["caption_qa"]["coverage_scope"],
                             "whole_video_caption_track")
            for key in ("production_approved", "production_ready", "publisher_eligible",
                        "queue_written", "published"):
                self.assertIs(report[key], False)


if __name__ == "__main__":
    unittest.main()
