import unittest

from astra_v2.story_visual_alignment_audit import audit_story


class StoryVisualAlignmentAuditTests(unittest.TestCase):
    def test_missing_prompt_is_flagged_and_never_approved(self):
        report = audit_story({"content_id": "story-1", "story_beats": [
            {"speech": "The fox opens the wooden gate."}
        ]})
        self.assertIn("missing_visual_prompt", report["scenes"][0]["flags"])
        self.assertFalse(report["approved_for_publication"])
        self.assertFalse(report["semantic_alignment_verified"])

    def test_low_literal_overlap_is_only_a_review_flag(self):
        report = audit_story({"story_beats": [
            {"speech": "The fox opens the wooden gate.",
             "visual_prompt": "A moonlit forest beneath distant stars."}
        ]})
        self.assertIn("low_literal_narration_overlap_review",
                      report["scenes"][0]["flags"])
        self.assertTrue(report["scenes"][0]["human_review_required"])

    def test_repeated_prompt_is_flagged_on_later_scene(self):
        prompt = "A fox opens a wooden gate beside a pine tree."
        report = audit_story({"story_beats": [
            {"speech": "The fox opens a wooden gate.", "visual_prompt": prompt},
            {"speech": "The fox closes a wooden gate.", "visual_prompt": prompt},
        ]})
        self.assertTrue(any(flag.startswith("repeated_visual_prompt_from_scene_001")
                            for flag in report["scenes"][1]["flags"]))

    def test_high_literal_overlap_does_not_claim_semantic_verification(self):
        report = audit_story({"story_beats": [
            {"speech": "The fox opens the wooden gate.",
             "visual_prompt": "A fox opens a wooden gate."}
        ]})
        self.assertGreater(report["scenes"][0]["literal_token_overlap"], 0.5)
        self.assertFalse(report["semantic_alignment_verified"])
        self.assertFalse(report["approved_for_publication"])

    def test_invalid_empty_story_rejected(self):
        with self.assertRaises(ValueError):
            audit_story({"story_beats": []})


if __name__ == "__main__":
    unittest.main()
