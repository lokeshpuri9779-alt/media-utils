"""Tests for the non-mutating caption lane queue preview."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_lane_queue_preview import build_caption_lane_queue_preview

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


class CaptionLaneQueuePreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.candidate = {
            "content_id": "caption-preview-01",
            "title": "A verified science short",
            "description": "A concise explanation.",
            "genre": "nonfiction", "format": "short",
            "renderer": "caption_only", "synthetic": True,
            "media": "rayvan-short.mp4",
            "caption_qa": {"status": "pass", "burned_in": True,
                           "covered_scenes": 3, "scene_count": 3,
                           "scene_coverage_complete": True,
                           "scene_coverage_scope": "source_scene_text_mapping_only",
                           "covered_words": 20},
            "content_lane": "science", "research_sources": [],
            "approved": False, "production_ready": False, "published": False,
        }
        self.projection = {
            "schema": "astra.caption.publisher_candidate_projection.v1",
            "candidate_id": self.candidate["content_id"],
            "candidate_sha256": "a" * 64, "video_sha256": "b" * 64,
            "captions_sha256": "c" * 64,
            "publisher_candidate_projection": self.candidate,
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "queue_written": False,
            "published": False, "live_duplicate_history_checked": False,
            "daily_quota_checked": False, "minimum_upload_spacing_checked": False,
        }
        projection_raw = json.dumps(self.projection).encode()
        (self.root / "publisher-candidate-projection.json").write_bytes(projection_raw)
        state = {"version": 2, "published": {}, "pending": {}, "attempts": 0,
                 "day": "2026-12-12"}
        self.state_path = self.root / "state.json"
        state_raw = json.dumps(state).encode()
        self.state_path.write_bytes(state_raw)
        self.bridge = {
            "schema": "astra.caption.projection_admission_bridge.v1",
            "snapshot_only": True,
            "projection_sha256": __import__("hashlib").sha256(projection_raw).hexdigest(),
            "durable_state_snapshot_sha256": __import__("hashlib").sha256(state_raw).hexdigest(),
            "admission_preflight": {"admission_preflight": "pass"},
        }
        (self.root / "projection-admission-preflight.json").write_text(
            json.dumps(self.bridge), encoding="utf-8")
        self.verified = {
            "verified": True, "candidate_id": self.candidate["content_id"],
            "candidate_sha256": "a" * 64, "video_sha256": "b" * 64,
            "captions_sha256": "c" * 64,
            "caption_qa": self.candidate["caption_qa"],
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "queue_written": False, "published": False,
        }

    def tearDown(self):
        self.tmp.cleanup()

    def build(self):
        with patch("astra_v2.caption_lane_queue_preview.verify_caption_production_approval",
                   return_value=self.verified):
            return build_caption_lane_queue_preview(
                bundle_dir=self.root, durable_state_path=self.state_path,
                independent_public_key="video-key", editorial_public_key="editorial-key",
                qa_registry_path=self.root / "qa.json", qa_public_key="qa-key",
                production_public_key="production-key", now=NOW)

    def test_creates_caption_lane_preview_without_queue_or_release_authority(self):
        result = self.build()
        preview = json.loads((self.root / "caption-lane-queue-preview.json").read_text())
        self.assertEqual(result["status"], "caption_lane_queue_preview_created_not_enqueued")
        self.assertEqual(preview["lane"], "caption_only_nonfiction")
        self.assertEqual(preview["queue_record_preview"]["renderer"], "caption_only")
        self.assertTrue(preview["queue_record_preview"]["description"].endswith("ASTRA-ID:caption-preview-01"))
        self.assertTrue(preview["release_authorization_required"])
        self.assertFalse(preview["release_authorized"])
        for key in ("production_approved", "production_ready", "publisher_eligible",
                    "queue_written", "published"):
            self.assertIs(preview[key], False)

    def test_rejects_missing_signed_scene_coverage(self):
        self.verified["caption_qa"]["scene_coverage_complete"] = False
        with self.assertRaisesRegex(ValueError, "scene_coverage_not_verified"):
            self.build()

    def test_rejects_projection_scene_qa_mismatch(self):
        self.verified["caption_qa"] = dict(self.candidate["caption_qa"])
        self.projection["publisher_candidate_projection"]["caption_qa"]["scene_count"] = 2
        projection_raw = json.dumps(self.projection).encode()
        (self.root / "publisher-candidate-projection.json").write_bytes(projection_raw)
        self.bridge["projection_sha256"] = __import__("hashlib").sha256(projection_raw).hexdigest()
        (self.root / "projection-admission-preflight.json").write_text(json.dumps(self.bridge))
        with self.assertRaisesRegex(ValueError, "projection_scene_qa_mismatch"):
            self.build()

    def test_rejects_changed_durable_snapshot(self):
        self.state_path.write_text(json.dumps({
            "version": 2, "published": {}, "pending": {}, "attempts": 0,
            "day": "2026-12-12", "last_attempt_at": None,
        }))
        with self.assertRaisesRegex(ValueError, "snapshot_changed"):
            self.build()

    def test_rejects_blocked_live_snapshot_preconditions(self):
        state = json.loads(self.state_path.read_text())
        state["pending"] = {"another-video": {"content_id": "other"}}
        self.state_path.write_text(json.dumps(state))
        bridge = dict(self.bridge)
        bridge["durable_state_snapshot_sha256"] = __import__("hashlib").sha256(
            self.state_path.read_bytes()).hexdigest()
        (self.root / "projection-admission-preflight.json").write_text(json.dumps(bridge))
        with self.assertRaisesRegex(ValueError, "admission_blocked"):
            self.build()

    def test_rejects_unverified_receipt(self):
        with patch("astra_v2.caption_lane_queue_preview.verify_caption_production_approval",
                   return_value={"verified": False}):
            with self.assertRaisesRegex(ValueError, "receipt_not_verified"):
                build_caption_lane_queue_preview(
                    bundle_dir=self.root, durable_state_path=self.state_path,
                    independent_public_key="video-key", editorial_public_key="editorial-key",
                    qa_registry_path=self.root / "qa.json", qa_public_key="qa-key",
                    production_public_key="production-key", now=NOW)

    def test_refuses_to_overwrite_preview(self):
        target = self.root / "caption-lane-queue-preview.json"
        target.write_text("preserve")
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertEqual(target.read_text(), "preserve")


if __name__ == "__main__":
    unittest.main()
