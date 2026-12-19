"""Regression tests for the illustrated willow-seed story prop."""
import unittest
from PIL import Image, ImageChops, ImageDraw

from astra_v2.pillow_duo_scene import _prop, infer_story_prop, scene_prop


class WillowSeedPropTests(unittest.TestCase):
    def test_seed_language_resolves_to_dedicated_prop(self):
        self.assertEqual(scene_prop({"speech": "Pip the rabbit found willow seeds beside the pond."}), "seeds")

    def test_explicit_seed_prop_is_supported(self):
        self.assertEqual(scene_prop({"story_prop": "seeds"}), "seeds")

    def test_authored_story_repeated_seed_object_is_inferred(self):
        story = {"story_beats": [
            {"speech": "Pip found willow seeds beside the pond."},
            {"speech": "The wind scattered the loose seeds."},
            {"speech": "Pip carried the seeds beneath a willow branch."},
            {"speech": "Green shoots appeared beside the pond."},
        ]}
        self.assertEqual(infer_story_prop(story), "seeds")

    def test_scattering_and_germination_render_distinct_frames(self):
        scattered = Image.new("RGB", (400, 400), (255, 255, 255))
        growing = Image.new("RGB", (400, 400), (255, 255, 255))
        _prop(ImageDraw.Draw(scattered), "seeds", 200, 200, 0.8, action="scatter")
        _prop(ImageDraw.Draw(growing), "seeds", 200, 200, 0.8, action="germinate")
        self.assertIsNotNone(ImageChops.difference(scattered, growing).getbbox())

    def test_seed_prop_draws_visible_artwork(self):
        image = Image.new("RGB", (400, 400), (255, 255, 255))
        _prop(ImageDraw.Draw(image), "seeds", 200, 200, 0.5, action="plant")
        self.assertIsNotNone(ImageChops.difference(
            image, Image.new("RGB", image.size, (255, 255, 255))
        ).getbbox())


if __name__ == "__main__":
    unittest.main()
