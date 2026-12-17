"""Focused, dependency-light tests for renderer metadata handoff."""
import json
import unittest

from astra_v2.story_handoff import approved_story_context


class StoryHandoffPropContextTests(unittest.TestCase):
    def test_condition_and_repair_transition_survive_handoff(self):
        story = {
            "story_beats": [
                {
                    "speech": "The parcel was broken.",
                    "visual": "parcel",
                    "story_prop": "parcel",
                    "story_prop_id": "parcel-1",
                    "story_prop_state": "damaged",
                    "story_prop_owner": None,
                },
                {
                    "speech": "Mara repaired the parcel.",
                    "visual": "parcel",
                    "story_prop": "parcel",
                    "story_prop_id": "parcel-1",
                    "story_prop_state": "repaired",
                    "story_prop_repair_transition": True,
                    "story_prop_owner": "mara",
                },
            ]
        }
        result = approved_story_context(story)
        self.assertEqual(result["story_beats"], story["story_beats"])
        self.assertEqual(result["story_beats"][0]["story_prop_state"], "damaged")
        self.assertEqual(result["story_beats"][1]["story_prop_state"], "repaired")
        self.assertTrue(result["story_beats"][1]["story_prop_repair_transition"])
        # The preload artifact stores candidate context as JSON; verify the
        # reviewed state survives that exact serialization boundary too.
        packaged = json.loads(json.dumps(result))
        self.assertEqual(packaged["story_beats"][0]["story_prop_state"], "damaged")
        self.assertEqual(packaged["story_beats"][1]["story_prop_state"], "repaired")
        self.assertTrue(packaged["story_beats"][1]["story_prop_repair_transition"])
        result["story_beats"][1]["story_prop_state"] = "damaged"
        self.assertEqual(story["story_beats"][1]["story_prop_state"], "repaired")


if __name__ == "__main__":
    unittest.main()
