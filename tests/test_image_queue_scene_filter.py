import tempfile
import unittest

from astra_v2.omniroute_image_assets import preproduce


class ImageQueueSceneFilterTests(unittest.TestCase):
    def test_only_missing_scene_is_sent_to_generator(self):
        queue = {"rewrites": [{
            "status": "awaiting_independent_editorial_approval",
            "gap_scene_ids": ["002"],
            "story": {
                "content_id": "filter-story",
                "title": "Scene filter test",
                "visual_bible": {"style": "warm illustrated storybook"},
                "story_beats": [
                    {"speech": "First scene happens.", "visual_prompt": "First scene"},
                    {"speech": "Second scene happens.", "visual_prompt": "Second scene"},
                    {"speech": "Third scene happens.", "visual_prompt": "Third scene"},
                ],
            },
        }]}
        prompts = []
        def generator(prompt):
            prompts.append(prompt)
            raise ValueError("test provider stop")
        with tempfile.TemporaryDirectory() as root:
            result = preproduce(queue, root, generator=generator, limit=3)
        self.assertEqual(len(prompts), 1)
        self.assertEqual(len(result["assets"]), 1)
        self.assertEqual(result["assets"][0]["scene_id"], "002")
        self.assertFalse(result["assets"][0]["approved"])
        self.assertFalse(result["assets"][0]["production_ready"])

    def test_empty_gap_list_generates_nothing(self):
        queue = {"rewrites": [{
            "status": "awaiting_independent_editorial_approval",
            "gap_scene_ids": [],
            "story": {"content_id": "empty-filter", "story_beats": [
                {"speech": "A complete scene exists."}]},
        }]}
        with tempfile.TemporaryDirectory() as root:
            result = preproduce(queue, root, generator=lambda prompt: self.fail("must not generate"))
        self.assertEqual(result["assets"], [])
        self.assertEqual(result["provider_calls"], 0)

    def test_invalid_gap_filter_fails_closed(self):
        queue = {"rewrites": [{
            "status": "awaiting_independent_editorial_approval",
            "gap_scene_ids": "002",
            "story": {"content_id": "bad-filter", "story_beats": [
                {"speech": "A complete scene exists."}]},
        }]}
        with tempfile.TemporaryDirectory() as root:
            result = preproduce(queue, root, generator=lambda prompt: self.fail("must not generate"))
        self.assertEqual(result["assets"][0]["status"], "invalid_scene_filter")
        self.assertFalse(result["production_ready"])


if __name__ == "__main__":
    unittest.main()
