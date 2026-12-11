"""Tests for the read-only caption publisher compatibility audit."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_publisher_compatibility_audit import (
    build_caption_publisher_compatibility_audit,
)


class CaptionPublisherCompatibilityAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.candidate = {
            "content_id": "caption-compat-01",
            "title": "A short explainer",
            "content_type": "science",
            "premise": "A simple science explanation.",
            "production_ready": False,
            "published": False,
        }
        (self.root / "candidate.json").write_text(json.dumps(self.candidate))
        (self.root / "rayvan-short.review.json").write_text(json.dumps({
            "status": "pass", "duration_seconds": 35.0,
            "caption_count": 4,
        }))
        caption_qa = {
            "status": "pass", "burned_in": True, "scene_count": 1,
            "covered_scenes": 1, "caption_phrases": 1,
            "covered_words": 2, "failures": [],
        }
        (self.root / "rayvan-short.captions.json").write_text(json.dumps({
            "captions": [{"start": 0, "end": 1, "caption": "A fact"}],
            "caption_qa": caption_qa,
        }))
        (self.root / "rayvan-short.mp4").write_bytes(b"mp4")
        (self.root / "production-approval.json").write_text(json.dumps({
            "record": {
                "candidate_id": self.candidate["content_id"],
                "decision": "approve_for_production_integration",
            },
            "signature_ed25519": "opaque",
        }))
        self.verified = {
            "status": "production_approval_signature_verified_for_integration_review",
            "verified": True,
            "candidate_id": self.candidate["content_id"],
            "production_approved": False,
            "production_ready": False,
            "publisher_eligible": False,
            "queue_written": False,
            "published": False,
        }

    def tearDown(self):
        self.tmp.cleanup()

    @patch("astra_v2.caption_publisher_compatibility_audit.verify_caption_production_approval")
    def test_reports_real_publisher_gaps_without_promoting_or_mutating_queue(self, verify):
        verify.return_value = self.verified
        report = build_caption_publisher_compatibility_audit(
            bundle_dir=self.root,
            independent_public_key="video-key",
            editorial_public_key="editorial-key",
            qa_registry_path="/outside/qa.signed.json",
            qa_public_key="qa-key",
            production_public_key="production-key",
        )
        self.assertFalse(report["publisher_compatible"])
        self.assertFalse(report["production_approved"])
        self.assertFalse(report["production_ready"])
        self.assertFalse(report["publisher_eligible"])
        self.assertFalse(report["queue_written"])
        self.assertFalse(report["published"])
        self.assertEqual(report["proposed_mapping_only"]["renderer"], "caption_only")
        self.assertIn(
            "publisher_requires_short_duration_strictly_between_50_and_60_seconds",
            report["blockers"],
        )
        self.assertEqual(report["duration_contracts"]["caption_renderer_seconds"]["minimum_exclusive"], 50.0)
        self.assertEqual(report["duration_contracts"]["batch_aggregator_seconds"]["maximum_exclusive"], 60.0)
        self.assertEqual(report["duration_contracts"]["signed_review_handoff_seconds"]["minimum_exclusive"], 50.0)
        self.assertNotIn("caption_renderer_and_review_package_duration_contracts_conflict", report["blockers"])
        self.assertTrue(report["publisher_required_fields_present"]["caption_qa.status_pass"])
        self.assertTrue(report["publisher_required_fields_present"]["caption_qa.burned_in_true"])
        self.assertNotIn("burned_in_caption_qa_missing_or_incomplete", report["blockers"])
        self.assertEqual(report["proposed_mapping_only"]["caption_qa"]["covered_words"], 2)
        self.assertTrue((self.root / "publisher-compatibility-audit.json").is_file())
        verify.assert_called_once()

    @patch("astra_v2.caption_publisher_compatibility_audit.verify_caption_production_approval")
    def test_rejects_any_upstream_publishable_flag(self, verify):
        verify.return_value = dict(self.verified, publisher_eligible=True)
        with self.assertRaisesRegex(ValueError, "must_remain_non_publishable"):
            build_caption_publisher_compatibility_audit(
                bundle_dir=self.root,
                independent_public_key="video-key",
                editorial_public_key="editorial-key",
                qa_registry_path="/outside/qa.signed.json",
                qa_public_key="qa-key",
                production_public_key="production-key",
            )
        self.assertFalse((self.root / "publisher-compatibility-audit.json").exists())

    @patch("astra_v2.caption_publisher_compatibility_audit.verify_caption_production_approval")
    def test_refuses_candidate_identity_mismatch(self, verify):
        verify.return_value = dict(self.verified, candidate_id="different-id")
        with self.assertRaisesRegex(ValueError, "candidate_identity_mismatch"):
            build_caption_publisher_compatibility_audit(
                bundle_dir=self.root,
                independent_public_key="video-key",
                editorial_public_key="editorial-key",
                qa_registry_path="/outside/qa.signed.json",
                qa_public_key="qa-key",
                production_public_key="production-key",
            )

    @patch("astra_v2.caption_publisher_compatibility_audit.verify_caption_production_approval")
    def test_refuses_overwrite_of_existing_audit(self, verify):
        verify.return_value = self.verified
        target = self.root / "publisher-compatibility-audit.json"
        target.write_text("keep")
        with self.assertRaises(FileExistsError):
            build_caption_publisher_compatibility_audit(
                bundle_dir=self.root,
                independent_public_key="video-key",
                editorial_public_key="editorial-key",
                qa_registry_path="/outside/qa.signed.json",
                qa_public_key="qa-key",
                production_public_key="production-key",
            )
        self.assertEqual(target.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
