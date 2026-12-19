"""Regression tests for authored actor-motion handoff into render shots."""
import unittest

from studio_renderer import _attach_authored_actor_actions


class AuthoredActorActionHandoffTests(unittest.TestCase):
    def test_single_subject_renderer_uses_authored_actor_action(self):
        from studio_renderer import _resolve_single_subject_action
        shot = {
            "story_subject": "rabbit",
            "story_action": "idle",
            "story_actor_actions": {"rabbit": "carry", "fox": "repair"},
        }
        self.assertEqual(_resolve_single_subject_action(shot), "carry")

    def test_single_subject_renderer_rejects_unsupported_authored_action(self):
        from studio_renderer import _resolve_single_subject_action
        shot = {
            "story_subject": "rabbit",
            "story_action": "walk",
            "story_actor_actions": {"rabbit": "teleport"},
        }
        self.assertEqual(_resolve_single_subject_action(shot), "walk")

    def test_matching_narration_preserves_per_character_actions(self):
        formatted = [
            {"speech": "Pip carried the seeds beneath a low willow branch."},
            {"speech": "After several warm days, green shoots appeared."},
        ]
        beats = [
            {
                "speech": "Pip carried the seeds beneath a low willow branch.",
                "story_actor_actions": {"rabbit": "carry"},
            },
            {
                "speech": "After several warm days, green shoots appeared.",
                "story_actor_actions": {"rabbit": "look"},
            },
        ]
        result = _attach_authored_actor_actions(formatted, beats)
        self.assertEqual(result[0]["story_actor_actions"], {"rabbit": "carry"})
        self.assertEqual(result[1]["story_actor_actions"], {"rabbit": "look"})

    def test_whitespace_is_normalized_but_other_narration_is_not_matched(self):
        formatted = [
            {"speech": "Pip   carried the seeds\n beneath a low willow branch."},
            {"speech": "Pip moved the seeds."},
        ]
        beats = [{
            "speech": "Pip carried the seeds beneath a low willow branch.",
            "story_actor_actions": {"rabbit": "carry"},
        }]
        _attach_authored_actor_actions(formatted, beats)
        self.assertEqual(formatted[0]["story_actor_actions"], {"rabbit": "carry"})
        self.assertNotIn("story_actor_actions", formatted[1])

    def test_ambiguous_duplicate_narration_fails_closed(self):
        formatted = [{"speech": "The rabbit watched the pond."}]
        beats = [
            {"speech": "The rabbit watched the pond.",
             "story_actor_actions": {"rabbit": "look"}},
            {"speech": "The rabbit watched the pond.",
             "story_actor_actions": {"rabbit": "walk"}},
        ]
        _attach_authored_actor_actions(formatted, beats)
        self.assertNotIn("story_actor_actions", formatted[0])

    def test_existing_renderer_action_metadata_is_replaced_only_by_authored_match(self):
        formatted = [
            {"speech": "The rabbit watched the pond.",
             "story_actor_actions": {"rabbit": "idle"}},
            {"speech": "An unrelated shot.", "story_actor_actions": {"owl": "look"}},
        ]
        beats = [{
            "speech": "The rabbit watched the pond.",
            "story_actor_actions": {"rabbit": "look"},
        }]
        _attach_authored_actor_actions(formatted, beats)
        self.assertEqual(formatted[0]["story_actor_actions"], {"rabbit": "look"})
        self.assertEqual(formatted[1]["story_actor_actions"], {"owl": "look"})


if __name__ == "__main__":
    unittest.main()
