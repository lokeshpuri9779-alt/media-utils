"""Tests for conservative scene-to-scene prop condition metadata."""
import unittest
from PIL import Image
from astra_v2.prop_state_continuity import assign_prop_states
from astra_v2.interaction_props import draw_interaction_prop


class PropStateContinuityTests(unittest.TestCase):
    def test_damage_repair_and_carry_forward(self):
        beats = [{"story_prop": "box", "speech": "The gift was broken."},
                 {"story_prop": "box", "speech": "The fox investigated."},
                 {"story_prop": "box", "speech": "The fox repaired the gift."},
                 {"story_prop": "box", "speech": "They carried it home."}]
        self.assertEqual([x.get("story_prop_state") for x in assign_prop_states(beats)],
                         ["damaged", "damaged", "repaired", "repaired"])

    def test_intentions_do_not_change_condition(self):
        beats = [{"story_prop": "box", "story_prop_state": "damaged"},
                 {"story_prop": "box", "speech": "They plan to repair it."}]
        self.assertEqual(assign_prop_states(beats)[1]["story_prop_state"], "damaged")

    def test_no_prop_no_state_inference(self):
        self.assertNotIn("story_prop_state", assign_prop_states(
            [{"speech": "The bridge broke."}])[0])

    def test_invalid_explicit_state_rejected(self):
        with self.assertRaises(ValueError):
            assign_prop_states([{"story_prop": "box", "story_prop_state": "magical"}])


    def test_renderer_depicts_explicit_parcel_condition(self):
        def render(state):
            image = Image.new("RGB", (1080, 1920), (0, 0, 0))
            shot = {
                "visual_prompt": "A person carries a box",
                "story_action": "carry",
                "story_prop_state": state,
            }
            self.assertTrue(draw_interaction_prop(image, shot, 0.5))
            return image.tobytes()

        intact = render("intact")
        damaged = render("damaged")
        repaired = render("repaired")
        self.assertNotEqual(intact, damaged)
        self.assertNotEqual(intact, repaired)
        self.assertNotEqual(damaged, repaired)

    def test_renderer_depicts_gate_condition_from_continuity_state(self):
        def render(state):
            image = Image.new("RGB", (1080, 1920), (0, 0, 0))
            shot = {
                "visual_prompt": "An orchard gate with a twine knot",
                "story_action": "idle",
                "story_prop_state": state,
            }
            self.assertTrue(draw_interaction_prop(image, shot, 0.5))
            return image.tobytes()

        intact = render("intact")
        damaged = render("damaged")
        repaired = render("repaired")
        self.assertNotEqual(intact, damaged)
        self.assertNotEqual(intact, repaired)
        self.assertNotEqual(damaged, repaired)

    def test_renderer_depicts_repair_tool_condition(self):
        def render(state):
            image = Image.new("RGB", (1080, 1920), (0, 0, 0))
            shot = {
                "visual_prompt": "A hammer and repair tools",
                "story_action": "repair",
                "story_prop_state": state,
            }
            self.assertTrue(draw_interaction_prop(image, shot, 0.5))
            return image.tobytes()

        intact = render("intact")
        damaged = render("damaged")
        repaired = render("repaired")
        self.assertNotEqual(intact, damaged)
        self.assertNotEqual(intact, repaired)
        self.assertNotEqual(damaged, repaired)

    def test_does_not_mutate_source(self):
        original = {"story_prop": "box", "speech": "The box cracked."}
        assign_prop_states([original])
        self.assertNotIn("story_prop_state", original)


if __name__ == "__main__":
    unittest.main()
