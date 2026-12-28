import unittest
from astra_v2.strict_ai_visual_preflight import require_reviewed_story_art


class StrictVisualPreflightTests(unittest.TestCase):
    def test_default_is_unchanged(self):
        self.assertFalse(require_reviewed_story_art({"genre": "fiction"}, environ={}))

    def test_renderer_validated_builtin_scene_does_not_need_ai_art_manifest(self):
        story = {
            "genre": "fiction",
            "content_id": "builtin-scene-1",
            "art_direction_status": "requires_artwork_review",
        }
        self.assertFalse(require_reviewed_story_art(
            story, environ={
                "ASTRA_REQUIRE_REVIEWED_AI_VISUALS": "1",
                "ASTRA_UNIFIED_STORY_ENGINE": "1",
            }))

    def test_builtin_scene_without_unified_renderer_still_requires_manifest(self):
        story = {
            "genre": "fiction",
            "content_id": "fallback-scene-1",
        }
        with self.assertRaisesRegex(ValueError, "reviewed_ai_visual_manifest_required"):
            require_reviewed_story_art(
                story, environ={"ASTRA_REQUIRE_REVIEWED_AI_VISUALS": "1"})

    def test_explicit_ai_art_requirement_still_fails_without_manifest(self):
        with self.assertRaisesRegex(ValueError, "reviewed_ai_visual_manifest_required"):
            require_reviewed_story_art({
                "genre": "fiction",
                "content_id": "ai-art-story",
                "requires_reviewed_ai_visuals": True,
            }, environ={"ASTRA_REQUIRE_REVIEWED_AI_VISUALS": "1"})

    def test_explicit_ai_art_requirement_accepts_manifest_for_downstream_validation(self):
        self.assertTrue(require_reviewed_story_art({
            "genre": "fiction",
            "content_id": "ai-art-story",
            "requires_reviewed_ai_visuals": True,
            "reviewed_art_manifest": "assets/reviewed.json",
        }, environ={"ASTRA_REQUIRE_REVIEWED_AI_VISUALS": "1"}))

    def test_any_supplied_manifest_is_forwarded_for_validation(self):
        self.assertTrue(require_reviewed_story_art({
            "genre": "fiction",
            "content_id": "story-with-manifest",
            "reviewed_art_manifest": "assets/reviewed.json",
        }, environ={"ASTRA_REQUIRE_REVIEWED_AI_VISUALS": "1"}))

    def test_other_genres_not_affected(self):
        self.assertFalse(require_reviewed_story_art(
            {"genre": "news", "requires_reviewed_ai_visuals": True},
            environ={"ASTRA_REQUIRE_REVIEWED_AI_VISUALS": "1"}))


if __name__ == "__main__":
    unittest.main()
