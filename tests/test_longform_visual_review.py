import unittest

from longform_visual_review import build_review_template, validate_visual_review


class LongformVisualReviewTests(unittest.TestCase):
    def setUp(self):
        self.report = {
            "content_id": "episode-123",
            "render_sha256": "a" * 64,
            "scenes": [
                {"id": "s1", "speech": "A ship enters the harbour.", "visual": "harbour"},
                {"id": "s2", "speech": "The lighthouse guides it.", "visual": "lighthouse"},
            ],
        }

    def test_template_is_pending_and_never_auto_approved(self):
        template = build_review_template(self.report)
        self.assertEqual(template["status"], "pending_review")
        self.assertFalse(template["approved_for_publication"])
        self.assertEqual(template["semantic_quality"], "not_human_verified")
        self.assertEqual(len(template["scenes"]), 2)

    def test_missing_review_fails_closed(self):
        result = validate_visual_review(self.report, None)
        self.assertFalse(result["pass"])
        self.assertIn("scene-by-scene visual review is missing", result["failures"])

    def test_every_scene_requires_positive_review(self):
        review = build_review_template(self.report)
        review.update(status="approved", approved_for_publication=True)
        for item in review["scenes"]:
            item.update(reviewed=True, depicts_narration=True, reviewer="editor")
        self.assertTrue(validate_visual_review(self.report, review)["pass"])

    def test_one_unverified_scene_blocks_review(self):
        review = build_review_template(self.report)
        review.update(status="approved", approved_for_publication=True)
        for item in review["scenes"]:
            item.update(reviewed=True, depicts_narration=True, reviewer="editor")
        review["scenes"][1]["depicts_narration"] = False
        result = validate_visual_review(self.report, review)
        self.assertFalse(result["pass"])
        self.assertTrue(any("s2" in failure for failure in result["failures"]))

    def test_duplicate_or_missing_scene_ids_block_review(self):
        review = build_review_template(self.report)
        review.update(status="approved", approved_for_publication=True)
        for item in review["scenes"]:
            item.update(reviewed=True, depicts_narration=True, reviewer="editor")
        review["scenes"][1]["scene_id"] = "s1"
        self.assertFalse(validate_visual_review(self.report, review)["pass"])

    def test_changed_render_hash_invalidates_previous_review(self):
        review = build_review_template(self.report)
        review.update(status="approved", approved_for_publication=True)
        for item in review["scenes"]:
            item.update(reviewed=True, depicts_narration=True, reviewer="editor")
        changed = dict(self.report, render_sha256="b" * 64)
        result = validate_visual_review(changed, review)
        self.assertFalse(result["pass"])
        self.assertIn("visual review SHA-256 fingerprint does not match render", result["failures"])

    def test_wrong_episode_review_cannot_be_reused(self):
        review = build_review_template(self.report)
        review.update(status="approved", approved_for_publication=True)
        for item in review["scenes"]:
            item.update(reviewed=True, depicts_narration=True, reviewer="editor")
        review["content_id"] = "different-episode"
        self.assertFalse(validate_visual_review(self.report, review)["pass"])


if __name__ == "__main__":
    unittest.main()
