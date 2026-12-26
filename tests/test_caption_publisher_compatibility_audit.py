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
            "performance_scenes": [
                {"scene_id": "hook", "speech": "A short explainer"},
            ],
        }
        (self.root / "candidate.json").write_text(json.dumps(self.candidate))
        (self.root / "rayvan-short.review.json").write_text(json.dumps({
            "status": "pass", "duration_seconds": 35.0,
            "caption_count": 4,
        }))
        (self.root / "rayvan-short.captions.json").write_text(json.dumps({
            "captions": [{"start": 0, "end": 1, "text": "A fact"}],
        }))
        (self.root / "rayvan-short.mp4").write_bytes(b"mp4")
        (self.root / "production-approval.json").write_text(json.dumps({
            "record": {
                "candidate_id": self.candidate["content_id"],
                "decision": "approve_for_production_integration",
                "caption_duration_profile": "legacy_review_28_40_v1",
            },
            "signature_ed25519": "opaque",
        }))
        self.verified = {
            "status": "production_approval_signature_verified_for_integration_review",
            "verified": True,
            "candidate_id": self.candidate["content_id"],
            "caption_duration_profile": "legacy_review_28_40_v1",
            "caption_qa": {
                "status": "pass",
                "burned_in": True,
                "coverage_scope": "whole_video_caption_track",
                "caption_coverage_complete": True,
                "scene_coverage_complete": False,
                "caption_phrases": 4,
                "covered_words": 42,
                "failures": [],
                "evidence": "signed_caption_sidecar_plus_independent_full_video_and_av_qa",
            },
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
        self.assertEqual(report["caption_duration_profile"], "legacy_review_28_40_v1")
        self.assertEqual(report["duration_contracts"]["caption_renderer_seconds"]["minimum"], 28.0)
        self.assertEqual(report["duration_contracts"]["batch_aggregator_seconds"]["maximum"], 40.0)
        self.assertTrue(report["publisher_required_fields_present"]["caption_qa.status_pass"])
        self.assertTrue(report["publisher_required_fields_present"]["caption_qa.burned_in_true"])
        self.assertTrue(report["publisher_required_fields_present"]["caption_qa.words_covered"])
        self.assertFalse(report["publisher_required_fields_present"]["caption_qa.scene_coverage_complete"])
        self.assertEqual(
            report["proposed_mapping_only"]["caption_qa"]["coverage_scope"],
            "whole_video_caption_track",
        )
        self.assertIn("caption_renderer_has_no_per_scene_caption_mapping", report["blockers"])
        self.assertNotIn("caption_sidecar_presence_does_not_prove_burned_in_caption_qa", report["blockers"])
        self.assertTrue((self.root / "publisher-compatibility-audit.json").is_file())
        verify.assert_called_once()

    @patch("astra_v2.caption_publisher_compatibility_audit.verify_caption_production_approval")
    def test_exact_per_scene_caption_mapping_satisfies_scene_coverage_contract(self, verify):
        self.verified["caption_qa"]["scene_coverage_complete"] = True
        verify.return_value = self.verified
        (self.root / "rayvan-short.captions.json").write_text(json.dumps({
            "scene_caption_coverage_complete": True,
            "scene_caption_coverage": [{
                "scene_index": 1, "scene_id": "hook",
                "expected_words": 3, "captioned_words": 3,
                "coverage_complete": True,
            }],
            "captions": [{
                "scene_index": 1, "scene_id": "hook",
                "start": 0, "end": 1, "caption": "A short explainer",
            }],
        }))
        report = build_caption_publisher_compatibility_audit(
            bundle_dir=self.root, independent_public_key="video-key",
            editorial_public_key="editorial-key", qa_registry_path="/outside/qa.signed.json",
            qa_public_key="qa-key", production_public_key="production-key")
        self.assertTrue(report["publisher_required_fields_present"]["caption_qa.scene_coverage_complete"])
        self.assertNotIn("caption_renderer_has_no_per_scene_caption_mapping", report["blockers"])
        self.assertFalse(report["publisher_eligible"])

    @patch("astra_v2.caption_publisher_compatibility_audit.verify_caption_production_approval")
    def test_rejects_caption_rows_reordered_across_source_scenes(self, verify):
        self.candidate["performance_scenes"] = [
            {"scene_id": "first", "speech": "First scene words"},
            {"scene_id": "second", "speech": "Second scene words"},
        ]
        (self.root / "candidate.json").write_text(json.dumps(self.candidate))
        (self.root / "rayvan-short.captions.json").write_text(json.dumps({
            "scene_caption_coverage_complete": True,
            "scene_caption_coverage": [
                {"scene_index": 1, "scene_id": "first", "expected_words": 3,
                 "captioned_words": 3, "coverage_complete": True},
                {"scene_index": 2, "scene_id": "second", "expected_words": 3,
                 "captioned_words": 3, "coverage_complete": True},
            ],
            "captions": [
                {"scene_index": 2, "scene_id": "second", "start": 0, "end": 1,
                 "caption": "Second scene words"},
                {"scene_index": 1, "scene_id": "first", "start": 1, "end": 2,
                 "caption": "First scene words"},
            ],
        }))
        self.verified["caption_qa"]["scene_coverage_complete"] = True
        verify.return_value = self.verified
        report = build_caption_publisher_compatibility_audit(
            bundle_dir=self.root, independent_public_key="video-key",
            editorial_public_key="editorial-key", qa_registry_path="/outside/qa.signed.json",
            qa_public_key="qa-key", production_public_key="production-key")
        self.assertFalse(report["publisher_required_fields_present"]["caption_qa.scene_coverage_complete"])
        self.assertIn("caption_renderer_has_no_per_scene_caption_mapping", report["blockers"])

    @patch("astra_v2.caption_publisher_compatibility_audit.verify_caption_production_approval")
    def test_flexible_publisher_profile_accepts_runtimes_over_sixty_seconds(self, verify):
        self.candidate["caption_duration_profile"] = "publisher_any_duration_v1"
        (self.root / "candidate.json").write_text(json.dumps(self.candidate))
        (self.root / "rayvan-short.review.json").write_text(json.dumps({
            "status": "pass", "duration_seconds": 27.05, "caption_count": 4,
        }))
        approval_path = self.root / "production-approval.json"
        approval = json.loads(approval_path.read_text())
        approval["record"]["caption_duration_profile"] = "publisher_any_duration_v1"
        approval_path.write_text(json.dumps(approval))
        verify.return_value = dict(self.verified, caption_duration_profile="publisher_any_duration_v1")
        report = build_caption_publisher_compatibility_audit(
            bundle_dir=self.root, independent_public_key="video-key",
            editorial_public_key="editorial-key", qa_registry_path="/outside/qa.signed.json",
            qa_public_key="qa-key", production_public_key="production-key")
        self.assertTrue(report["observed_duration_compatibility"]["renderer_contract_pass"])
        self.assertTrue(report["observed_duration_compatibility"]["review_handoff_contract_pass"])
        self.assertTrue(report["observed_duration_compatibility"]["publisher_contract_pass"])
        self.assertEqual(report["duration_contracts"]["publisher_seconds"]["minimum_exclusive"], 0.0)
        self.assertEqual(report["duration_contracts"]["publisher_seconds"]["maximum_inclusive"], 180.0)
        self.assertNotIn("actual_render_duration_fails_selected_duration_profile", report["blockers"])

    @patch("astra_v2.caption_publisher_compatibility_audit.verify_caption_production_approval")
    def test_exactly_180_seconds_passes_and_over_180_fails_platform_boundary(self, verify):
        self.candidate["caption_duration_profile"] = "publisher_any_duration_v1"
        (self.root / "candidate.json").write_text(json.dumps(self.candidate))
        (self.root / "rayvan-short.review.json").write_text(json.dumps({
            "status": "pass", "duration_seconds": 180.0, "caption_count": 4,
        }))
        approval_path = self.root / "production-approval.json"
        approval = json.loads(approval_path.read_text())
        approval["record"]["caption_duration_profile"] = "publisher_any_duration_v1"
        approval_path.write_text(json.dumps(approval))
        verify.return_value = dict(self.verified, caption_duration_profile="publisher_any_duration_v1")
        report = build_caption_publisher_compatibility_audit(
            bundle_dir=self.root, independent_public_key="video-key",
            editorial_public_key="editorial-key", qa_registry_path="/outside/qa.signed.json",
            qa_public_key="qa-key", production_public_key="production-key")
        self.assertTrue(report["observed_duration_compatibility"]["publisher_contract_pass"])
        self.assertEqual(report["duration_contracts"]["publisher_seconds"]["maximum_inclusive"], 180.0)
        (self.root / "publisher-compatibility-audit.json").unlink()
        (self.root / "rayvan-short.review.json").write_text(json.dumps({
            "status": "pass", "duration_seconds": 180.001, "caption_count": 4,
        }))
        report = build_caption_publisher_compatibility_audit(
            bundle_dir=self.root, independent_public_key="video-key",
            editorial_public_key="editorial-key", qa_registry_path="/outside/qa.signed.json",
            qa_public_key="qa-key", production_public_key="production-key")
        self.assertFalse(report["observed_duration_compatibility"]["publisher_contract_pass"])
        self.assertEqual(report["duration_contracts"]["publisher_seconds"]["maximum_inclusive"], 180.0)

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
