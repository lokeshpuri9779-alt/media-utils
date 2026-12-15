import unittest
from PIL import Image, ImageChops, ImageDraw

from astra_v2.pillow_duo_scene import draw_market_bell_scene


class MarketBellSceneTests(unittest.TestCase):
    def render(self, speech):
        image = Image.new("RGB", (1080, 1920), "white")
        result = draw_market_bell_scene(
            ImageDraw.Draw(image),
            {
                "story_title": "The Mouse and the Market Bell",
                "story_visual_seed": "mouse-market-bell",
                "headline": "BRASS DUST ON THE GROUND",
                "speech": speech,
                "visual_prompt": "bell: " + speech,
            },
            0.5,
        )
        return result, image

    def test_market_bell_scene_draws_its_authored_set(self):
        drawn, image = self.render(
            "The mouse followed tiny brass filings between the market stalls, but the trail disappeared beneath a delivery cart."
        )
        self.assertTrue(drawn)
        self.assertIsNotNone(ImageChops.difference(
            image, Image.new("RGB", image.size, "white")
        ).getbbox())

    def test_cart_trap_and_rehung_bell_are_distinct_story_states(self):
        trapped_drawn, trapped = self.render(
            "The mouse crawled beneath the cart and found the bell wedged "
            "beside a wheel with its pull rope wrapped around the axle."
        )
        restored_drawn, restored = self.render(
            "The mouse freed the rope and hung the bell back in its frame, then rang it as the market opened."
        )
        self.assertTrue(trapped_drawn, "trapped beat must retain the episode-level market identity")
        self.assertTrue(restored_drawn, "restored beat must retain the episode-level market identity")
        self.assertIsNotNone(ImageChops.difference(trapped, restored).getbbox())

    def test_unrelated_story_does_not_receive_market_props(self):
        image = Image.new("RGB", (1080, 1920), "white")
        self.assertFalse(draw_market_bell_scene(
            ImageDraw.Draw(image),
            {"story_visual_seed": "owl-observatory-clock",
             "speech": "The owl checked the clock."},
            0.5,
        ))
        self.assertIsNone(ImageChops.difference(
            image, Image.new("RGB", image.size, "white")
        ).getbbox())


if __name__ == "__main__":
    unittest.main()
