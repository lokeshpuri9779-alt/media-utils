"""Tests for fresh caption-lane preflight; no queue/state mutation."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_lane_fresh_preflight import build_caption_lane_fresh_preflight

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)


class CaptionLaneFreshPreflightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        self.candidate = {
            "content_id": "fresh-caption-01",
            "title": "Fresh caption short",
            "description": "A checked description.",
            "format": "short", "renderer": "caption_only",
            "production_ready": False, "approved": False, "published": False,
        }
        (self.bundle / "publisher-candidate-projection.json").write_text(json.dumps({
            "publisher_candidate_projection": self.candidate,
        }), encoding="utf-8")
        self.state_path = self.root / "astra_v2_state.json"
        self.state_path.write_text(json.dumps({
            "version": 2, "published": {}, "pending": {},
            "attempts": 0, "day": "2026-12-13",
        }), encoding="utf-8")
        self.result = {
            "candidate_id": self.candidate["content_id"],
            "expires_at": "2026-12-13T18:00:00+00:00",
        }

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, *, fetched="2026-12-13T11:59:00+00:00", commit="a" * 40):
        with patch("astra_v2.caption_lane_fresh_preflight.verify_caption_lane_release_authorization",
                   return_value=self.result):
            return build_caption_lane_fresh_preflight(
                bundle_dir=self.bundle, authorization_path=self.root / "auth.json",
                release_public_key="release", independent_public_key="video",
                editorial_public_key="editorial", qa_registry_path=self.root / "qa.json",
                qa_public_key="qa", production_public_key="production",
                durable_state_path=self.state_path, snapshot_fetched_at=fetched,
                snapshot_commit=commit, now=NOW,
            )

    def test_passes_read_only_and_reports_external_platform_check_missing(self):
        result = self.build()
        report = json.loads((self.bundle / "caption-lane-fresh-preflight.json").read_text())
        self.assertEqual(result["status"], "caption_lane_fresh_preflight_passed_read_only")
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["queue_written"])
        self.assertFalse(result["published"])
        self.assertFalse(report["external_platform_quota_checked"])
        self.assertTrue(report["external_platform_duplicate_check_required"])

    def test_rejects_stale_snapshot(self):
        with self.assertRaisesRegex(ValueError, "snapshot_stale"):
            self.build(fetched="2026-12-13T11:50:00+00:00")

    def test_rejects_invalid_commit(self):
        with self.assertRaisesRegex(ValueError, "commit_invalid"):
            self.build(commit="not-a-commit")

    def test_rejects_changed_or_blocked_admission_state(self):
        state = json.loads(self.state_path.read_text())
        state["pending"] = {"other": {"content_id": "other"}}
        self.state_path.write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError, "fresh_caption_admission_blocked"):
            self.build()

    def test_refuses_overwrite(self):
        (self.bundle / "caption-lane-fresh-preflight.json").write_text("keep")
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertEqual((self.bundle / "caption-lane-fresh-preflight.json").read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
