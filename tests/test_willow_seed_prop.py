"""Regression tests for the illustrated willow-seed story prop."""
import unittest
from PIL import Image, ImageChops

from astra_v2.pillow_duo_scene import _prop, scene_prop


class WillowSeedPropTests(unittest.TestCase):
    def test_seed_language_resolves_to_dedicated_prop(self):
        self.assertEqual(scene_prop({"speech": "Pip gathered willow seeds beside the pond."}), "seeds")

    def test_explicit_seed_prop_is_supported(self):
        self.assertEqual(scene_prop({"story_prop": "seeds"}), "seeds")

    def test_seed_prop_draws_visible_artwork(self):
        image = Image.new("RGB", (400, 400), (255, 255, 255))
        _prop(ImageDraw(image), "seeds", 200, 200, 0.5, action="plant")
        self.assertIsNotNone(ImageChops.difference(
            image, Image.new("RGB", image.size, (255, 255, 255))
        ).getbbox())


def ImageDraw(image):
    from PIL import ImageDraw as PillowImageDraw
    return PillowImageDraw.Draw(image)


if __name__ == "__main__":
    unittest.main()
