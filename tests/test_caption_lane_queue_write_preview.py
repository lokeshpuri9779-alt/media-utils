"""Tests for final caption queue-write preview; no queue or publisher mutation."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_lane_queue_write_preview import (
    build_caption_lane_queue_write_preview,
)

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
CHANNEL = "UC" + "a" * 22


class CaptionLaneQueueWritePreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.preview = {
            "schema": "astra.caption.lane_queue_preview.v1",
            "candidate_id": "caption-001",
            "lane": "caption_only_nonfiction",
            "queue_record_preview": {
                "content_id": "caption-001", "title": "Test", "description": "Test",
                "genre": "nonfiction", "format": "short", "renderer": "caption_only",
                "synthetic": True, "media": {"sha256": "b" * 64},
                "caption_qa": {"status": "pass", "scene_coverage_complete": True,
                               "scene_count": 2,
                               "scene_coverage_scope": "source_scene_text_mapping_only"},
                "content_lane": "science",
                "research_sources": [],
            },
            "evidence": {
                "candidate_sha256": "a" * 64, "video_sha256": "b" * 64,
                "captions_sha256": "c" * 64,
            },
            "release_authorization_required": True, "release_authorized": False,
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "queue_written": False, "published": False,
        }
        (self.root / "caption-lane-queue-preview.json").write_text(
            json.dumps(self.preview), encoding="utf-8")
        self.receipt = self.root / "platform-preflight.json"
        self.receipt.write_text('{"record":{},"signature_ed25519":"AA=="}', encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def verified(self, **changes):
        value = {
            "status": "caption_lane_platform_preflight_verified_read_only",
            "candidate_id": "caption-001", "channel_id": CHANNEL,
            "platform_duplicate_check": "clear",
            "platform_quota_and_spacing_check": "clear",
            "evidence_expires_at": "2026-12-13T12:00:50+00:00",
            "production_approved": False, "publisher_eligible": False,
            "queue_written": False, "published": False,
        }
        value.update(changes)
        return value

    def build(self, **verified_changes):
        with patch(
            "astra_v2.caption_lane_queue_write_preview.verify_caption_lane_platform_preflight",
            return_value=self.verified(**verified_changes),
        ) as verifier:
            result = build_caption_lane_queue_write_preview(
                bundle_dir=self.root, platform_receipt_path=self.receipt,
                platform_public_key="trusted-key", expected_channel_id=CHANNEL, now=NOW)
        verifier.assert_called_once()
        return result

    def test_creates_non_mutating_preview_bound_to_receipt(self):
        result = self.build()
        self.assertEqual(result["status"], "caption_lane_queue_write_preview_created_not_enqueued")
        report = json.loads((self.root / "caption-lane-queue-write-preview.json").read_text())
        self.assertEqual(report["candidate_id"], "caption-001")
        self.assertEqual(report["channel_id"], CHANNEL)
        self.assertTrue(report["requires_separate_live_queue_activation"])
        self.assertFalse(report["publisher_eligible"])
        self.assertFalse(report["queue_written"])
        self.assertFalse(report["published"])
        self.assertFalse((self.root / "astra-state.json").exists())

    def test_rejects_missing_scene_coverage_in_queue_record(self):
        self.preview["queue_record_preview"]["caption_qa"]["scene_coverage_complete"] = False
        (self.root / "caption-lane-queue-preview.json").write_text(json.dumps(self.preview))
        with self.assertRaisesRegex(ValueError, "scene_coverage_not_verified"):
            self.build()

    def test_rejects_channel_mismatch(self):
        with self.assertRaisesRegex(ValueError, "channel_mismatch"):
            self.build(channel_id="UC" + "z" * 22)

    def test_rejects_non_clear_platform_preflight(self):
        with self.assertRaisesRegex(ValueError, "not_clear"):
            self.build(platform_duplicate_check="blocked")

    def test_rejects_non_caption_short_queue_record(self):
        self.preview["queue_record_preview"]["renderer"] = "studio"
        (self.root / "caption-lane-queue-preview.json").write_text(json.dumps(self.preview))
        with self.assertRaisesRegex(ValueError, "queue_record_type_invalid"):
            self.build()

    def test_rejects_already_authorized_or_published_preview(self):
        self.preview["published"] = True
        (self.root / "caption-lane-queue-preview.json").write_text(json.dumps(self.preview))
        with self.assertRaisesRegex(ValueError, "must_remain_non_publishable"):
            self.build()

    def test_refuses_overwrite(self):
        target = self.root / "caption-lane-queue-write-preview.json"
        target.write_text("existing")
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertEqual(target.read_text(), "existing")


if __name__ == "__main__":
    unittest.main()
