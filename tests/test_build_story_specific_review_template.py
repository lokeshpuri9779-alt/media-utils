"""Fail-closed tests for story-specific review template generation."""
import unittest

from tools.build_story_specific_review_template import build_story_review_template


class StorySpecificReviewTemplateTests(unittest.TestCase):
    def setUp(self):
        self.story = {"content_id": "story-a"}
        self.receipt = {
            "schema": "astra.visual.asset.review-receipt.v1",
            "human_visual_decisions_validated": True,
            "production_approval": False,
            "publication_approval": False,
            "manifest_modified": False,
            "assets": [
                {"asset_id": "asset-a", "sha256": "a" * 64, "decision": "approve"},
                {"asset_id": "asset-b", "sha256": "b" * 64, "decision": "reject"},
            ],
        }

    def test_maps_approved_visual_asset_but_keeps_story_gates_open(self):
        result = build_story_review_template(
            self.story, self.receipt, {"asset-a": "001"}, 2
        )
        self.assertEqual(result["unmapped_scenes"], ["002"])
        asset = result["assets"][0]
        self.assertEqual(asset["story_content_id"], "story-a")
        self.assertIsNone(asset["semantic_match"])
        self.assertIsNone(asset["character_continuity"])
        self.assertFalse(asset["story_specific_approved"])
        self.assertFalse(result["archive_receipt_created"])
        self.assertFalse(result["production_approval"])
        self.assertFalse(result["publication_approval"])
        self.assertFalse(result["manifest_modified"])

    def test_rejects_mapping_of_visually_rejected_asset(self):
        with self.assertRaisesRegex(ValueError, "rejected_visual_asset_cannot_be_mapped"):
            build_story_review_template(self.story, self.receipt, {"asset-b": "001"}, 1)

    def test_rejects_duplicate_scene_mapping(self):
        receipt = dict(self.receipt)
        receipt["assets"] = [self.receipt["assets"][0],
                             {"asset_id": "asset-c", "sha256": "c" * 64, "decision": "approve"}]
        with self.assertRaisesRegex(ValueError, "multiple_assets_mapped_to_same_scene"):
            build_story_review_template(self.story, receipt,
                                        {"asset-a": "001", "asset-c": "001"}, 1)

    def test_rejects_unknown_asset_and_invalid_receipt(self):
        with self.assertRaisesRegex(ValueError, "mapping_contains_unknown_asset"):
            build_story_review_template(self.story, self.receipt, {"missing": "001"}, 1)
        bad = dict(self.receipt)
        bad["publication_approval"] = True
        with self.assertRaisesRegex(ValueError, "invalid_visual_review_receipt"):
            build_story_review_template(self.story, bad, {}, 1)


if __name__ == "__main__":
    unittest.main()
