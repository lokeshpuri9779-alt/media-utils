"""Tests for the read-only caption projection/admission bridge."""
import json
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from pathlib import Path

from astra_v2.caption_projection_admission_bridge import (
    build_caption_projection_admission_bridge,
)

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


class CaptionProjectionAdmissionBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.candidate = {
            "content_id": "caption-bridge-01",
            "title": "A verified science short",
            "description": "A concise explanation.",
            "genre": "nonfiction",
            "format": "short",
            "renderer": "caption_only",
            "synthetic": True,
            "media": "rayvan-short.mp4",
            "caption_qa": {"status": "pass", "burned_in": True,
                           "coverage_scope": "whole_video_caption_track",
                           "caption_coverage_complete": True,
                           "caption_phrases": 8, "covered_words": 20,
                           "failures": [], "scene_coverage_complete": True,
                           "scene_count": 3},
            "approved": False, "production_ready": False, "published": False,
        }
        self.projection = {
            "schema": "astra.caption.publisher_candidate_projection.v1",
            "candidate_id": self.candidate["content_id"],
            "candidate_sha256": "a" * 64,
            "video_sha256": "b" * 64,
            "captions_sha256": "c" * 64,
            "publisher_candidate_projection": self.candidate,
            "publisher_required_fields_present": {
                k: True for k in ("content_id", "title", "description", "genre",
                                  "format", "renderer", "synthetic", "media",
                                  "caption_qa")
            } | {"caption_qa.scene_coverage_complete": True},
            "publication_rejection": "not_production_ready",
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "queue_written": False,
            "published": False, "live_duplicate_history_checked": False,
            "daily_quota_checked": False, "minimum_upload_spacing_checked": False,
        }
        (self.root / "publisher-candidate-projection.json").write_text(
            json.dumps(self.projection), encoding="utf-8")
        self.state_path = self.root / "state.json"
        self.state_path.write_text(json.dumps({
            "version": 2, "published": {}, "pending": {}, "attempts": 0,
            "day": "2026-12-12",
        }), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _build(self):
        verified = {
            "verified": True,
            "candidate_id": self.candidate["content_id"],
            "candidate_sha256": "a" * 64,
            "video_sha256": "b" * 64,
            "captions_sha256": "c" * 64,
            "caption_qa": self.candidate["caption_qa"],
            "production_approved": False,
            "production_ready": False,
            "publisher_eligible": False,
            "queue_written": False,
            "published": False,
        }
        with patch(
            "astra_v2.caption_projection_admission_bridge.verify_caption_production_approval",
            return_value=verified,
        ):
            return build_caption_projection_admission_bridge(
                bundle_dir=self.root, durable_state_path=self.state_path,
                independent_public_key="trusted-video-key",
                editorial_public_key="trusted-editorial-key",
                qa_registry_path=self.root / "external-qa-registry.json",
                qa_public_key="trusted-qa-key",
                production_public_key="trusted-production-key",
                now=NOW)

    def test_passes_snapshot_preflight_without_release_authority(self):
        result = self._build()
        report = json.loads((self.root / "projection-admission-preflight.json").read_text())
        self.assertEqual(result["admission_preflight"], "pass")
        self.assertTrue(report["snapshot_only"])
        self.assertFalse(report["live_duplicate_history_checked"])
        self.assertFalse(report["live_quota_checked"])
        for key in ("production_approved", "production_ready", "publisher_eligible",
                    "queue_written", "published"):
            self.assertIs(report[key], False)

    def test_rejects_incomplete_scene_coverage(self):
        self.projection["publisher_required_fields_present"][
            "caption_qa.scene_coverage_complete"
        ] = False
        (self.root / "publisher-candidate-projection.json").write_text(
            json.dumps(self.projection), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "required_fields_incomplete"):
            self._build()

    def test_rejects_candidate_scene_qa_not_bound_to_signed_receipt(self):
        self.projection["publisher_candidate_projection"]["caption_qa"][
            "scene_coverage_complete"
        ] = False
        (self.root / "publisher-candidate-projection.json").write_text(
            json.dumps(self.projection), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "scene_qa_not_bound_to_signed_receipt"):
            self._build()

    def test_rejects_projection_that_claims_publishability(self):
        self.projection["publisher_candidate_projection"]["production_ready"] = True
        (self.root / "publisher-candidate-projection.json").write_text(
            json.dumps(self.projection), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "review_only"):
            self._build()

    def test_rejects_missing_or_malformed_projection_hash(self):
        self.projection["video_sha256"] = "not-a-sha256"
        (self.root / "publisher-candidate-projection.json").write_text(
            json.dumps(self.projection), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "hash_invalid"):
            self._build()

    def test_rejects_projection_hash_not_bound_to_verified_signature(self):
        with patch(
            "astra_v2.caption_projection_admission_bridge.verify_caption_production_approval",
            return_value={
                "verified": True, "candidate_id": self.candidate["content_id"],
                "candidate_sha256": "a" * 64, "video_sha256": "d" * 64,
                "captions_sha256": "c" * 64, "production_approved": False,
                "production_ready": False, "publisher_eligible": False,
                "queue_written": False, "published": False,
            },
        ):
            with self.assertRaisesRegex(ValueError, "signed_evidence_mismatch"):
                build_caption_projection_admission_bridge(
                    bundle_dir=self.root, durable_state_path=self.state_path,
                    independent_public_key="video-key",
                    editorial_public_key="editorial-key",
                    qa_registry_path=self.root / "qa.json",
                    qa_public_key="qa-key", production_public_key="production-key",
                    now=NOW,
                )

    def test_rejects_unverified_production_receipt(self):
        with patch(
            "astra_v2.caption_projection_admission_bridge.verify_caption_production_approval",
            return_value={"verified": False},
        ):
            with self.assertRaisesRegex(ValueError, "receipt_not_verified"):
                build_caption_projection_admission_bridge(
                    bundle_dir=self.root, durable_state_path=self.state_path,
                    independent_public_key="video-key",
                    editorial_public_key="editorial-key",
                    qa_registry_path=self.root / "qa.json",
                    qa_public_key="qa-key", production_public_key="production-key",
                    now=NOW,
                )

    def test_rejects_stale_durable_day(self):
        state = json.loads(self.state_path.read_text())
        state["day"] = "2026-12-11"
        self.state_path.write_text(json.dumps(state), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "day_stale_or_future"):
            self._build()

    def test_refuses_to_overwrite_existing_report(self):
        target = self.root / "projection-admission-preflight.json"
        target.write_text("preserve", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            self._build()
        self.assertEqual(target.read_text(), "preserve")


if __name__ == "__main__":
    unittest.main()
