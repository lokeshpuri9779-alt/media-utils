"""Regression tests for the explicit mystery renderer compatibility boundary."""

import unittest

from studio_renderer import prepare_renderer_story


class MysteryRendererCompatibilityTests(unittest.TestCase):
    def test_mystery_uses_fiction_visual_grammar_without_mutating_authored_story(self):
        story = {
            "genre": "mystery",
            "content_id": "mystery-renderer-regression",
            "title": "The Lantern Under the Ice",
            "story_beats": [{"speech": "A light appears beneath the frozen lake."}],
            "editorial_status": "unreviewed",
            "production_ready": False,
        }

        renderer_story = prepare_renderer_story(story)

        self.assertIsNot(renderer_story, story)
        self.assertEqual(renderer_story["genre"], "fiction")
        self.assertEqual(story["genre"], "mystery")
        self.assertEqual(renderer_story["content_id"], story["content_id"])
        self.assertEqual(renderer_story["title"], story["title"])
        self.assertEqual(renderer_story["editorial_status"], "unreviewed")
        self.assertFalse(renderer_story["production_ready"])

    def test_fiction_input_is_returned_unchanged(self):
        story = {"genre": "fiction", "title": "An authored story"}
        self.assertIs(prepare_renderer_story(story), story)

    def test_nonfiction_input_is_returned_unchanged(self):
        story = {"genre": "current", "title": "A current affairs short"}
        self.assertIs(prepare_renderer_story(story), story)

    def test_invalid_input_fails_closed(self):
        with self.assertRaisesRegex(TypeError, "story must be a dictionary"):
            prepare_renderer_story(None)


if __name__ == "__main__":
    unittest.main()
