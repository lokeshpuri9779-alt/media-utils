"""Regression coverage for authored stories that match the current Studio renderer."""
import importlib.util
import os
import unittest
from unittest.mock import patch

from astra_v2.anthology_stories import catalog

STUDIO_DEPS_AVAILABLE = all(
    importlib.util.find_spec(name) is not None
    for name in ("PIL", "numpy", "httpx", "imageio_ffmpeg")
)


class RendererCompatibleAnthologyTests(unittest.TestCase):
    def test_new_story_has_explicit_cast_environment_and_scene_directions(self):
        story = next(
            item for item in catalog()
            if item["title"] == "The Fox and the Stuck Garden Gate"
        )
        self.assertEqual(story["story_cast"], ["fox"])
        self.assertEqual(story["story_environment"], "garden")
        self.assertEqual(len(story["story_beats"]), 4)
        self.assertTrue(all(beat.get("visual_prompt") for beat in story["story_beats"]))
        self.assertTrue(all(beat["visual"] in {"forest", "door"}
                            for beat in story["story_beats"]))
        self.assertFalse(story["production_ready"])
        self.assertTrue(story["validation_candidate"])
        self.assertEqual(story["art_direction_status"], "incomplete")

    def test_no_anthology_story_claims_production_readiness_without_visual_bible(self):
        stories = catalog()
        self.assertGreater(len(stories), 0)
        for item in stories:
            with self.subTest(title=item["title"]):
                self.assertFalse(item["production_ready"])
                self.assertTrue(item["validation_candidate"])
                self.assertEqual(item["art_direction_status"], "incomplete")

    @unittest.skipUnless(STUDIO_DEPS_AVAILABLE, "Studio dependencies checked in readiness CI")
    @patch.dict(os.environ, {"ASTRA_UNIFIED_STORY_ENGINE": "1"})
    def test_all_authored_beats_use_the_supported_solo_renderer(self):
        from PIL import Image
        from astra_v2.unified_story_engine import draw_story_frame
        from studio_renderer import make_plan

        story = next(
            item for item in catalog()
            if item["title"] == "The Fox and the Stuck Garden Gate"
        )
        plan = make_plan(dict(story))
        self.assertEqual(len(plan), 4)
        modes = []
        for shot in plan:
            frame = Image.new("RGB", (1080, 1920), (12, 20, 32))
            modes.append(draw_story_frame(frame, shot, 0.5))
            self.assertNotEqual(shot.get("story_action"), "idle")
        self.assertEqual(modes, ["solo"] * 4)


if __name__ == "__main__":
    unittest.main()
