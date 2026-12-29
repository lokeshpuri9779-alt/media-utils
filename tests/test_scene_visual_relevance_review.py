"""Regression tests for review-only scene-to-visual relevance evidence."""
import unittest

from astra_v2.scene_visual_relevance_review import build_scene_visual_relevance_review


class SceneVisualRelevanceReviewTests(unittest.TestCase):
    def test_unrelated_or_unsubstantiated_shot_is_flagged_for_human_review(self):
        beat = {
            "speech": "Imagine a forgotten inventor's workshop.",
            "visual_prompt": "A cluttered workshop with brass tools and a workbench.",
            "planned_visual": "abstract orbital circles on a blue gradient",
            "planned_subject": "orbital geometry",
        }
        review = build_scene_visual_relevance_review(beat, {
            "scene": "abstract-background",
            "scene_source": "generic_backdrop",
            "matched_term": "background",
        })
        self.assertTrue(review["review_required"])
        self.assertEqual(review["status"], "evidence_incomplete_pending_human_review")
        self.assertEqual(review["priority"], "high")
        self.assertIn("scene_specific_asset_provenance_incomplete", review["reason_codes"])
        self.assertEqual(review["comparison_context"]["narration"], beat["speech"])
        self.assertEqual(review["comparison_context"]["planned_visual"],
                         "abstract orbital circles on a blue gradient")
        self.assertEqual(review["human_verdict"], "pending")
        self.assertFalse(review["automated_semantic_verdict"])
        self.assertFalse(review["publication_approval"])

    def test_scene_asset_evidence_is_attached_but_never_auto_passed(self):
        beat = {
            "speech": "The inventor opens the workshop door.",
            "visual_prompt": "The inventor opens a wooden workshop door.",
            "planned_visual": "wooden workshop doorway",
            "planned_subject": "workshop door",
        }
        review = build_scene_visual_relevance_review(beat, {
            "scene": "workshop",
            "scene_source": "story_environment",
            "matched_term": "workshop",
            "asset": {
                "id": "workshop-door-01",
                "path": "art/workshop-door.png",
                "sha256": "a" * 64,
            },
        })
        self.assertEqual(review["status"], "evidence_attached_pending_human_comparison")
        self.assertEqual(review["priority"], "standard")
        self.assertEqual(review["comparison_context"]["asset_id"], "workshop-door-01")
        self.assertEqual(review["human_verdict"], "pending")
        self.assertFalse(review["automated_semantic_verdict"])
        self.assertFalse(review["publication_approval"])

    def test_missing_shot_is_explicitly_flagged(self):
        review = build_scene_visual_relevance_review({"speech": "A train arrives."}, None)
        self.assertEqual(review["priority"], "high")
        self.assertIn("shot_not_aligned_to_story_beat", review["reason_codes"])


if __name__ == "__main__":
    unittest.main()
