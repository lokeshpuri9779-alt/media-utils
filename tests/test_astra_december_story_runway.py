"""Regression tests for the December renderer-simple story runway batch."""
import hashlib
import unittest

from astra_v2.creative import script_duration_preflight
from astra_v2.directed_scene_contract import directed_scene_issue
from astra_v2.production_story_gate import candidate_issues
from astra_v2.story_forge import catalog


EXPECTED_KEYS = {
    "fox-echoing-orchard",
    "otter-blue-tidepool",
    "squirrel-winter-bell",
}


class DecemberStoryRunwayTests(unittest.TestCase):
    def test_new_batch_is_registered_and_duration_ready(self):
        stories = catalog()
        by_id = {story["content_id"]: story for story in stories}
        expected_ids = {
            "rayvan-forge-" + hashlib.sha256(key.encode()).hexdigest()[:16]
            for key in EXPECTED_KEYS
        }
        self.assertTrue(expected_ids.issubset(by_id))
        for content_id in expected_ids:
            story = by_id[content_id]
            with self.subTest(story=story["title"]):
                self.assertEqual(story["kind"], "authored_causal_story")
                self.assertTrue(story["production_ready"])
                self.assertEqual(len(story["story_beats"]), 4)
                self.assertTrue(script_duration_preflight(story))
                self.assertTrue(all(len(beat["speech"].split()) >= 9
                                    for beat in story["story_beats"]))
                self.assertTrue(all(directed_scene_issue({
                    **beat,
                    "story_title": story["title"],
                    "story_subject": story.get("subject", ""),
                    "story_cast": story.get("story_cast", []),
                }) is None for beat in story["story_beats"]))

    def test_new_batch_keeps_independent_publication_and_novelty_gates(self):
        stories = catalog()
        expected_ids = {
            "rayvan-forge-" + hashlib.sha256(key.encode()).hexdigest()[:16]
            for key in EXPECTED_KEYS
        }
        selected = [story for story in stories if story["content_id"] in expected_ids]
        self.assertEqual(len(selected), 3)
        for story in selected:
            with self.subTest(story=story["title"]):
                self.assertEqual(candidate_issues(story, history=()), [])


if __name__ == "__main__":
    unittest.main()
