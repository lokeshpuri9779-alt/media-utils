"""Tests for read-only publisher candidate projection."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_publisher_candidate_projection import (
    build_caption_publisher_candidate_projection,
)


class CaptionPublisherCandidateProjectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.candidate = {
            "content_id": "caption-projection-01",
            "title": "A useful science puzzle",
            "content_type": "science_explained",
            "premise": (
                "A short explanation explores why a familiar scientific observation "
                "works differently than most people expect, using a clear example "
                "and a practical explanation that viewers can follow."
            ),
            "question": "Would you have predicted this result before seeing the explanation?",
            "approved": False,
            "production_ready": False,
            "published": False,
        }
        (self.root / "candidate.json").write_text(json.dumps(self.candidate))
        (self.root / "rayvan-short.mp4").write_bytes(b"v" * 4096)
        (self.root / "rayvan-short.captions.json").write_text(json.dumps({"captions": []}))
        self.caption_qa = {
            "status": "pass", "burned_in": True,
            "coverage_scope": "whole_video_caption_track",
            "caption_coverage_complete": True,
            "scene_coverage_complete": False, "scene_count": 0,
            "caption_phrases": 3, "covered_words": 14,
            "failures": [],
            "evidence": "signed_caption_sidecar_plus_independent_full_video_and_av_qa",
        }
        self.verified = {
            "verified": True,
            "candidate_id": self.candidate["content_id"],
            "candidate_sha256": "candidate-hash",
            "video_sha256": "video-hash",
            "captions_sha256": "captions-hash",
            "caption_qa": self.caption_qa,
            "production_approved": False,
            "production_ready": False,
            "publisher_eligible": False,
            "queue_written": False,
            "published": False,
        }

    def tearDown(self):
        self.tmp.cleanup()

    def _build(self):
        return build_caption_publisher_candidate_projection(
            bundle_dir=self.root,
            independent_public_key="video-key",
            editorial_public_key="editorial-key",
            qa_registry_path="/outside/qa-registry.json",
            qa_public_key="qa-key",
            production_public_key="production-key",
        )

    @patch("astra_v2.caption_publisher_candidate_projection.verify_caption_production_approval")
    def test_projects_publisher_fields_but_keeps_release_blocked(self, verify):
        verify.return_value = self.verified
        result = self._build()
        projection = json.loads((self.root / "publisher-candidate-projection.json").read_text())
        candidate = projection["publisher_candidate_projection"]
        self.assertEqual(candidate["content_id"], self.candidate["content_id"])
        self.assertEqual(candidate["title"], self.candidate["title"])
        self.assertIn(self.candidate["premise"], candidate["description"])
        self.assertIn(self.candidate["question"], candidate["description"])
        self.assertEqual(candidate["genre"], "nonfiction")
        self.assertEqual(candidate["format"], "short")
        self.assertEqual(candidate["renderer"], "caption_only")
        self.assertIs(candidate["synthetic"], True)
        self.assertEqual(candidate["caption_qa"], self.caption_qa)
        self.assertFalse(candidate["production_ready"])
        self.assertEqual(projection["publication_rejection"], "not_production_ready")
        queue = projection["queue_compatibility"]
        self.assertTrue(queue["caption_only_nonfiction_route_exists"])
        self.assertTrue(queue["caption_lane_queue_preview_supported"])
        self.assertTrue(queue["signed_platform_preflight_supported"])
        self.assertTrue(queue["single_upload_authorization_supported"])
        self.assertFalse(queue["persistent_queue_writer_implemented"])
        self.assertFalse(projection["publisher_required_fields_present"]["caption_qa.scene_coverage_complete"])
        self.assertIn("scene_caption_mapping_and_independent_av_scene_coverage_attestation_required", queue["blockers"])
        self.assertIn(
            "persistent_queue_writer_not_implemented; current_supported_route_is_signed_one_shot_release",
            queue["blockers"],
        )
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["queue_written"])
        self.assertFalse(result["published"])
        verify.assert_called_once()

    @patch("astra_v2.caption_publisher_candidate_projection.verify_caption_production_approval")
    def test_uses_explicit_description_when_candidate_has_one(self, verify):
        verify.return_value = self.verified
        self.candidate["description"] = "Editorially supplied description."
        self.candidate["research_sources"] = [
            {"publisher": "Example Research Desk", "url": "https://example.com/source"}
        ]
        (self.root / "candidate.json").write_text(json.dumps(self.candidate))
        self._build()
        projection = json.loads((self.root / "publisher-candidate-projection.json").read_text())
        self.assertEqual(
            projection["publisher_candidate_projection"]["description"],
            "Editorially supplied description.",
        )
        self.assertEqual(projection["description_source"], "candidate_description")
        self.assertEqual(projection["research_source_count"], 1)
        self.assertEqual(
            projection["publisher_candidate_projection"]["research_sources"],
            self.candidate["research_sources"],
        )

    @patch("astra_v2.caption_publisher_candidate_projection.verify_caption_production_approval")
    def test_rejects_any_upstream_publishable_flag(self, verify):
        verify.return_value = dict(self.verified, publisher_eligible=True)
        with self.assertRaisesRegex(ValueError, "must_remain_non_publishable"):
            self._build()
        self.assertFalse((self.root / "publisher-candidate-projection.json").exists())

    @patch("astra_v2.caption_publisher_candidate_projection.verify_caption_production_approval")
    def test_rejects_missing_caption_qa(self, verify):
        verify.return_value = dict(self.verified, caption_qa=None)
        with self.assertRaisesRegex(ValueError, "caption_render_qa_not_verified"):
            self._build()

    @patch("astra_v2.caption_publisher_candidate_projection.verify_caption_production_approval")
    def test_refuses_overwrite_of_existing_projection(self, verify):
        verify.return_value = self.verified
        target = self.root / "publisher-candidate-projection.json"
        target.write_text("keep")
        with self.assertRaises(FileExistsError):
            self._build()
        self.assertEqual(target.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
