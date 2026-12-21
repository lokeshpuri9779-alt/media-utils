"""Independent approval intake rejects incomplete or mismatched packages."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.reviewed_artwork_intake import validate_package
from artwork_review_test_utils import reviewer_keypair, signed_archive_review


class ReviewedIntakeTests(unittest.TestCase):
    def setUp(self):
        self.private_key, public_key = reviewer_keypair()
        self.key_patch = patch.dict("os.environ", {"ASTRA_ART_REVIEW_PUBLIC_KEY": public_key})
        self.key_patch.start()
        self.addCleanup(self.key_patch.stop)
    def test_complete_package_and_fail_closed_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            story, receipt, decisions = (root / name for name in ("story.json", "receipt.json", "decisions.json"))
            story.write_text(json.dumps({"content_id": "story-a"}))
            digest = "a" * 64
            receipt.write_text(json.dumps({"schema": "astra.artwork.archive.v1", "approved": 0, "assets": [
                {"id": "a", "status": "pending_review", "source_status": "review_only", "story_content_id": "story-a", "scene_id": "001",
                 "category": "background", "artifact": {"sha256": digest, "uri": "test://art"}}]}))
            approved = signed_archive_review(json.loads(receipt.read_text())["assets"][0], self.private_key)
            decisions.write_text(json.dumps({"a": approved}))
            with patch("studio_renderer.make_plan", return_value=[{}]):
                self.assertEqual(validate_package(story, receipt, decisions)["approved_assets"], 1)
            legacy = {"approved": True, "sha256": digest,
                      "semantic_match": True, "character_continuity": True}
            decisions.write_text(json.dumps({"a": legacy}))
            with patch("studio_renderer.make_plan", return_value=[{}]):
                with self.assertRaisesRegex(ValueError, "artwork review document schema is invalid"):
                    validate_package(story, receipt, decisions)
            decisions.write_text(json.dumps({"a": approved}))
            with patch("studio_renderer.make_plan", return_value=[{}, {}]):
                with self.assertRaisesRegex(ValueError, "incomplete_reviewed_artwork_package"):
                    validate_package(story, receipt, decisions)
            invalid = signed_archive_review(json.loads(receipt.read_text())["assets"][0], self.private_key,
                                            semantic_match=False)
            decisions.write_text(json.dumps({"a": invalid}))
            with patch("studio_renderer.make_plan", return_value=[{}]):
                with self.assertRaisesRegex(ValueError, "independent visual review is incomplete"):
                    validate_package(story, receipt, decisions)


    def test_duplicate_ids_and_orphaned_approvals_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            story, receipt, decisions = (root / name for name in ("story.json", "receipt.json", "decisions.json"))
            story.write_text(json.dumps({"content_id": "story-a"}))
            digest = "a" * 64
            asset = {"id": "a", "status": "pending_review", "source_status": "review_only", "story_content_id": "story-a", "scene_id": "001",
                     "category": "background", "artifact": {"sha256": digest, "uri": "test://art"}}
            approved = signed_archive_review(asset, self.private_key)
            receipt.write_text(json.dumps({"schema": "astra.artwork.archive.v1", "approved": 0, "assets": [asset, asset]}))
            decisions.write_text(json.dumps({"a": approved}))
            with patch("studio_renderer.make_plan", return_value=[{}]):
                with self.assertRaisesRegex(ValueError, "duplicate_or_invalid_archive_asset_id"):
                    validate_package(story, receipt, decisions)
            receipt.write_text(json.dumps({"schema": "astra.artwork.archive.v1", "approved": 0, "assets": [asset]}))
            decisions.write_text(json.dumps({"a": approved, "missing": approved}))
            with patch("studio_renderer.make_plan", return_value=[{}]):
                with self.assertRaisesRegex(ValueError, "orphaned_artwork_approval"):
                    validate_package(story, receipt, decisions)


if __name__ == "__main__":
    unittest.main()
