"""Regression coverage for visible seed-planting character motion."""
import unittest
from unittest.mock import patch

from astra_v2.story_action_motion import actor_action_tracks, choose_action, infer_actor_actions
from astra_v2.unified_story_engine import _draw_solo
from PIL import Image


class SeedPlantingMotionTests(unittest.TestCase):
    def test_narration_infers_plant_action_for_rabbit(self):
        self.assertEqual(
            infer_actor_actions("Pip the rabbit plants the willow seeds.", ["rabbit"]),
            {"rabbit": "plant"},
        )

    def test_explicit_plant_action_is_supported(self):
        shot = {"story_action": "look", "story_actor_actions": {"rabbit": "plant"}}
        self.assertEqual(actor_action_tracks(shot, ["rabbit"])["rabbit"], "plant")

    def test_plant_verb_is_recognized_as_action(self):
        self.assertEqual(choose_action({"action": "Pip plants the seeds"}), "plant")

    def test_planting_action_reaches_seed_prop_with_hand_target(self):
        image = Image.new("RGB", (1080, 1920), "white")
        captured = {}
        def actor(*args, **kwargs):
            captured.update(action=args[5], hand_target=kwargs.get("hand_target"))
        shot = {
            "story_cast": ["rabbit"],
            "speech": "Pip the rabbit plants the willow seeds in the soft soil.",
            "story_actor_actions": {"rabbit": "plant"},
            "story_action": "look",
        }
        with patch("astra_v2.unified_story_engine.scene_prop", return_value="seeds"), \
             patch("astra_v2.unified_story_engine.prop_position", return_value=(540, 1100)), \
             patch("astra_v2.unified_story_engine._actor", side_effect=actor), \
             patch("astra_v2.unified_story_engine._prop"):
            _draw_solo(image, shot, 0.5)
        self.assertEqual(captured["action"], "plant")
        self.assertEqual(captured["hand_target"], (540, 1100))


if __name__ == "__main__":
    unittest.main()
