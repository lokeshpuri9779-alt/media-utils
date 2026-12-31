"""Regression coverage for authored stories that match the current Studio renderer."""
import importlib.util
import os
import unittest
from unittest.mock import patch

from astra_v2.anthology_stories import _plot_fingerprint, catalog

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
        self.assertTrue(story["production_ready"])
        self.assertEqual(story["art_direction_status"], "requires_artwork_review")

    def test_every_anthology_story_has_a_stable_narrative_fingerprint(self):
        first = catalog()
        second = {item["content_id"]: item for item in catalog()}
        self.assertGreater(len(first), 0)
        for item in first:
            with self.subTest(content_id=item["content_id"]):
                fingerprint = item.get("plot_fingerprint", "")
                self.assertRegex(fingerprint, r"^[0-9a-f]{64}$")
                self.assertEqual(fingerprint, _plot_fingerprint([
                    (beat.get("headline", ""), beat.get("speech", ""),
                     beat.get("visual", ""), beat.get("label", ""),
                     beat.get("story_beat", ""))
                    for beat in item["story_beats"]
                ]))
                self.assertEqual(fingerprint, second[item["content_id"]]["plot_fingerprint"])

    def test_artwork_review_status_does_not_override_renderer_readiness(self):
        stories = catalog()
        self.assertGreater(len(stories), 0)
        for item in stories:
            with self.subTest(title=item["title"]):
                self.assertTrue(item["production_ready"])
                self.assertEqual(item["art_direction_status"], "requires_artwork_review")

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
