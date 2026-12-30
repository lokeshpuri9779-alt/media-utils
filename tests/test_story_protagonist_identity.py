"""Regression tests for protagonist identity independent of scene/prop cues."""
import unittest

from astra_v2.story_forge import catalog, _protagonist_visual_for_key
from astra_v2.story_visuals import select_subject
from astra_v2.openai_creative import VISUALS


class ProtagonistIdentityTests(unittest.TestCase):
    def test_story_key_must_explicitly_start_with_supported_species(self):
        self.assertEqual(_protagonist_visual_for_key("fox-rain-garden"), "fox")
        self.assertEqual(_protagonist_visual_for_key("otter-library-key"), "otter")
        self.assertIsNone(_protagonist_visual_for_key("beaver-bridge-detour"))
        self.assertIsNone(_protagonist_visual_for_key("foxhound-rain-garden"))
        self.assertIsNone(_protagonist_visual_for_key("unknown-story"))

    def test_catalog_preserves_scene_cues_and_adds_separate_protagonist(self):
        stories = catalog(limit=2000)
        story = next(item for item in stories if item["title"] == "The Fox and the Rain Garden")
        self.assertEqual(story["story_protagonist"], "fox")
        self.assertEqual([beat["visual"] for beat in story["story_beats"]],
                         ["forest", "planet", "forest", "forest"])
        self.assertTrue(all(beat["visual"] not in VISUALS
                            for beat in story["story_beats"]))

    def test_pronoun_only_beat_uses_authored_lead_not_scene_icon(self):
        story = {"title": "The Fox and the Rain Garden", "story_protagonist": "fox"}
        shot = {
            "visual_intent": "He reached the crossing and looked around.",
            "visual_prompt": "door: He reached the crossing and looked around.",
            "visual": "door",
        }
        self.assertEqual(select_subject(story, shot), "fox")

    def test_explicit_scene_character_overrides_authored_lead_for_that_beat(self):
        story = {"title": "The Fox and the Rain Garden", "story_protagonist": "fox"}
        shot = {
            "visual_intent": "A rabbit opened the gate and waved.",
            "visual_prompt": "forest: A rabbit opened the gate and waved.",
            "visual": "forest",
        }
        self.assertEqual(select_subject(story, shot), "rabbit")

    def test_unsupported_identity_is_not_falsely_tagged(self):
        self.assertIsNone(_protagonist_visual_for_key("badger-midnight-pie"))
        stories = catalog(limit=2000)
        story = next(item for item in stories if item["title"] == "The Badger and the Midnight Pie")
        self.assertNotIn("story_protagonist", story)
        self.assertEqual(story["story_beats"][0]["visual"], "door")


if __.result?.commit_sha){} 
