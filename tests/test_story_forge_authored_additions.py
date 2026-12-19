"""Regression checks for independently authored experimental stories."""
import unittest
from astra_v2.story_forge import catalog
from astra_v2.publication_quality import publication_rejection

LONGFORM_EXPECTED = {"The Copper Fin Rescue"}

EXPECTED = {
    "The Raccoon and the Midnight Bakery",
    "The Penguin and the Silent Trumpet",
    "The Beaver and the Floating Garden",
    "The Mole and the Lantern Path",
    "The Otter and the Paper Boat Race",
    "The Badger and the Vanishing Music",
    "The Fox and the Festival of Shadows",
    "The Fox and the Harbor Lantern",
    "The Otter and the Library Key",
    "The Owl and the Observatory Clock",
    "The Mouse and the Market Bell",
    "The Copper Fin Rescue",
    "The Chest Blocking Fernwood Path",
    "The Fox and the Frosted Fern",
    "The Otter and the Round Stone",
    "The Owl and the Dawn Dew",
    "The Rabbit and the Willow Seeds",
    "The Squirrel and the Pine Cone",
}

class AuthoredAdditionsTests(unittest.TestCase):
    def test_new_authored_stories_are_discoverable(self):
        stories = catalog()
        selected = [s for s in stories if s["title"] in EXPECTED]
        self.assertEqual({s["title"] for s in selected}, EXPECTED)
        for story in selected:
            self.assertEqual(story["kind"], "authored_causal_story")
            if story["title"] in {"The Fox and the Frosted Fern", "The Otter and the Round Stone", "The Owl and the Dawn Dew", "The Rabbit and the Willow Seeds", "The Squirrel and the Pine Cone"}:
                self.assertEqual(story["story_environment"], "forest")
                self.assertTrue(all(beat["visual"] == "forest" for beat in story["story_beats"]))
            self.assertEqual(len(story["story_beats"]), 4)
            self.assertEqual([b["story_beat"] for b in story["story_beats"]],
                             ["reveal", "build", "twist", "payoff"])
            self.assertIsNone(publication_rejection(story))
            self.assertTrue(all(len(b["speech"].split()) >= 9 for b in story["story_beats"]))
            if story["title"] == "The Copper Fin Rescue":
                self.assertTrue(all(41 <= len(b["speech"].split()) <= 43
                                    for b in story["story_beats"]))
                self.assertEqual(
                    [b["story_actor_actions"] for b in story["story_beats"]],
                    [
                        {"fox": "walk", "rabbit": "walk"},
                        {"rabbit": "open", "fox": "carry"},
                        {"fox": "push", "rabbit": "carry"},
                        {"rabbit": "carry", "fox": "walk"},
                    ],
                )
            if story["title"] == "The Chest Blocking Fernwood Path":
                self.assertTrue(all(41 <= len(b["speech"].split()) <= 43
                                    for b in story["story_beats"]))
                self.assertEqual(
                    [b["story_actor_actions"] for b in story["story_beats"]],
                    [
                        {"fox": "walk", "rabbit": "look"},
                        {"rabbit": "push", "fox": "open"},
                        {"fox": "carry", "rabbit": "carry"},
                        {"fox": "pull", "rabbit": "pull"},
                    ],
                )
                from astra_v2.pillow_duo_scene import scene_pair
                for beat in story["story_beats"]:
                    self.assertEqual(scene_pair({
                        "speech": beat["speech"], "visual_prompt": beat["visual_prompt"],
                    }), ("fox", "rabbit"))
            # The renderer and review packet must receive the scene action,
            # not only a one-word prop label such as "clock" or "door".
            for beat in story["story_beats"]:
                self.assertIn(beat["speech"], beat["visual_prompt"])
                self.assertEqual(beat["visual_intent"], beat["speech"])
                self.assertTrue(beat["visual"].strip())


    def test_new_scenes_have_explicit_taxonomy_backdrops(self):
        from astra_v2.visual_artifact_backdrop import infer_consistent_story_scene
        expected = {
            "The Fox and the Harbor Lantern": "harbor",
            "The Otter and the Library Key": "library",
            "The Owl and the Observatory Clock": "observatory",
            "The Mouse and the Market Bell": "village",
            "The Copper Fin Rescue": "forest",
            "The Chest Blocking Fernwood Path": "forest",
        }
        stories = {s["title"]: s for s in catalog(limit=10000)}
        for title, scene in expected.items():
            with self.subTest(title=title):
                story = stories[title]
                self.assertEqual(story["story_environment"], scene)
                self.assertEqual(infer_consistent_story_scene(story), scene)
                self.assertIsNone(publication_rejection(story))
                self.assertEqual(len(story["story_beats"]), 4)

    def test_longform_story_respects_current_renderer_gate(self):
        from unittest.mock import patch
        from astra_v2.production_story_gate import approved_authored_candidates
        from astra_v2.publication_quality import publication_rejection
        from astra_v2.pillow_duo_scene import scene_pair, infer_story_prop

        stories = catalog(limit=2048)
        story = next(s for s in stories
                     if s["title"] == "The Copper Fin Rescue")
        # Exercise the same fail-closed renderer setting used in publisher CI.
        with patch.dict("os.environ", {"ASTRA_UNIFIED_STORY_ENGINE": "1"}):
            approved = approved_authored_candidates(stories)
            approved_ids = {s["content_id"] for s in approved}
            self.assertNotIn(story["content_id"], approved_ids)
            self.assertTrue((publication_rejection(story) or "").startswith(
                "renderer_incompatible:"
            ))
        self.assertEqual(infer_story_prop(story), "rocket")
        for beat in story["story_beats"]:
            shot = {"speech": beat["speech"], "visual_prompt": beat["visual_prompt"]}
            self.assertEqual(scene_pair(shot), ("fox", "rabbit"))

    def test_used_story_is_not_selected_again(self):
        stories = [s for s in catalog() if s["title"] in EXPECTED]
        self.assertEqual(len(stories), len(EXPECTED))
        ids = [s["content_id"] for s in stories]
        fingerprints = [s["plot_fingerprint"] for s in stories]
        self.assertEqual(len(set(ids)), len(ids))
        self.assertEqual(len(set(fingerprints)), len(fingerprints))
        for story in stories:
            excluded = catalog(excluded_ids={story["content_id"]}, limit=10000)
            self.assertNotIn(story["content_id"], {s["content_id"] for s in excluded})
            excluded = catalog(excluded_plot_hashes={story["plot_fingerprint"]}, limit=10000)
            self.assertNotIn(story["content_id"], {s["content_id"] for s in excluded})

if __name__ == "__main__":
    unittest.main()
