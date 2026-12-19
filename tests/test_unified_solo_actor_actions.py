"""Regression tests for authored action routing in solo story scenes."""
import unittest
from unittest.mock import patch
from PIL import Image

from astra_v2.unified_story_engine import _draw_solo


class SoloActorActionTests(unittest.TestCase):
    def test_authored_actor_action_reaches_solo_puppet(self):
        image = Image.new("RGB", (1080, 1920), "white")
        shot = {
            "story_cast": ["rabbit"],
            "speech": "The rabbit waves to the forest.",
            "story_actor_actions": {"rabbit": "wave"},
            "story_action": "look",
        }
        captured = {}

        def capture_actor(draw, name, x, y, t, action, mood, idx, **kwargs):
            captured["name"] = name
            captured["action"] = action

        with patch("astra_v2.pillow_duo_scene._stage"), \\
             patch("astra_v2.pillow_duo_scene.draw_market_bell_scene"), \\
             patch("astra_v2.pillow_duo_scene._actor", side_effect=capture_actor), \\
             patch("astra_v2.pillow_duo_scene.scene_prop", return_value=None), \\
             patch("astra_v2.pillow_duo_scene.prop_position", return_value=(540, 900)), \\
             patch("astra_v2.procedural_visual_library.character_recipe", return_value=None), \\
             patch("astra_v2.procedural_visual_library.visual_identity", return_value="rabbit"):
            _draw_solo(image, shot, 0.5)

        self.assertEqual(captured, {"name": "rabbit", "action": "wave"})

    def test_solo_action_falls_back_to_shot_action_without_authored_entry(self):
        image = Image.new("RGB", (1080, 1920), "white")
        shot = {"story_cast": ["rabbit"], "speech": "The rabbit watches.",
                "story_action": "look", "story_actor_actions": {}}
        captured = {}

        def capture_actor(draw, name, x, y, t, action, mood, idx, **kwargs):
            captured["action"] = action

        with patch("astra_v2.pillow_duo_scene._stage"), \\
             patch("astra_v2.pillow_duo_scene.draw_market_bell_scene"), \\
             patch("astra_v2.pillow_duo_scene._actor", side_effect=capture_actor), \\
             patch("astra_v2.pillow_duo_scene.scene_prop", return_value=None), \\
             patch("astra_v2.pillow_duo_scene.prop_position", return_value=(540, 900)), \\
             patch("astra_v2.procedural_visual_library.character_recipe", return_value=None), \\
             patch("astra_v2.procedural_visual_library.visual_identity", return_value="rabbit"):
            _draw_solo(image, shot, 0.5)

        self.assertEqual(captured["action"], "look")


if __name__ == "__main__":
    unittest.main()
