import unittest
from astra_v2.free_story_engine import catalog
from astra_v2.pillow_scene_direction import story_setting


class FreeStoryTests(unittest.TestCase):
    def test_unique_complete_original_stories(self):
        stories = catalog()
        self.assertGreaterEqual(len(stories), 3)
        self.assertEqual(len({s["content_id"] for s in stories}), len(stories))
        self.assertEqual(len({s["title"].casefold() for s in stories}), len(stories))
        for story in stories:
            expected_ready = bool(story.get("story_environment")) and all(beat.get("visual_prompt") for beat in story["story_beats"])
            self.assertEqual(story["production_ready"], expected_ready)
            self.assertEqual(len(story["story_beats"]), 4)
            self.assertTrue(story["question"])
            self.assertTrue(story["answer"])
            for beat in story["story_beats"]:
                self.assertTrue(beat["speech"])
                self.assertTrue(beat["visual"])


    def test_new_candidates_fit_short_duration_and_single_actor_grammar(self):
        stories = catalog()
        by_id = {story["content_id"]: story for story in stories}
        for key in ("fox-bell-spring", "owl-vanishing-stars",
                    "otter-stone-crossing", "rabbit-warm-spring"):
            import hashlib
            content_id = "rayvan-free-original-" + hashlib.sha256(key.encode()).hexdigest()[:16]
            story = by_id[content_id]
            beats = story["story_beats"]
            words = sum(len(beat["speech"].split()) for beat in beats)
            self.assertGreaterEqual(words, 154)
            self.assertLessEqual(words, 168)
            actor = key.split("-")[0]
            for beat in beats:
                self.assertGreaterEqual(len(beat["speech"].split()), 36)
                self.assertLessEqual(len(beat["speech"].split()), 42)
                self.assertEqual(beat["visual"], actor)
                self.assertIn(actor, beat["speech"].lower())


    def test_production_ready_animal_stories_fit_unified_studio_actor_grammar(self):
        from astra_v2.unified_story_engine import validate_story_shot

        stories = [story for story in catalog() if story.get("production_ready")]
        self.assertGreaterEqual(len(stories), 4)
        for story in stories:
            with self.subTest(title=story["title"]):
                for beat in story["story_beats"]:
                    shot = {
                        **beat,
                        "story_title": story["title"],
                        "story_environment": story["story_environment"],
                        "story_cast": [beat["visual"]],
                    }
                    self.assertEqual(validate_story_shot(shot), "solo")


    def test_animal_story_foreground_stage_matches_resolved_background_scene(self):
        for story in (s for s in catalog() if s.get("production_ready")):
            with self.subTest(title=story["title"]):
                for beat in story["story_beats"]:
                    shot = {
                        **beat,
                        "story_environment": story["story_environment"],
                    }
                    self.assertEqual(
                        story_setting(shot),
                        story["story_environment"],
                        msg=f"foreground/background scene mismatch: {shot}",
                    )


    def test_unsupported_deer_story_cannot_fall_through_to_generic_icons(self):
        from astra_errors import CreativeReject
        from astra_v2.unified_story_engine import validate_story_shot

        shot = {
            "story_title": "The Deer and the Silent Telegraph",
            "speech": "A deer at the mountain station discovered the telegraph had stopped.",
            "visual_prompt": "A deer at a mountain station beside a telegraph.",
            "story_cast": [],
        }
        with self.assertRaisesRegex(CreativeReject, "unsupported animal actor"):
            validate_story_shot(shot)

    def test_unsupported_moose_title_blocks_pronoun_only_followup_scenes(self):
        from astra_errors import CreativeReject
        from astra_v2.unified_story_engine import validate_story_shot

        # The first frame may happen to contain a bird glyph, but that does
        # not prove the same protagonist, envelope, stamp and delivery action
        # are rendered across later pronoun-only beats.
        shot = {
            "story_title": "The Moose and the Moon Mail",
            "speech": "She carried it through the village but the rain had erased the name and house number.",
            "visual_prompt": "A quiet village doorway beneath the moon.",
            "visual": "door",
            "story_cast": [],
        }
        with self.assertRaisesRegex(CreativeReject, "unsupported animal actor"):
            validate_story_shot(shot)

    def test_engineer_cannot_disappear_into_a_generic_signal_icon(self):
        from astra_errors import CreativeReject
        from astra_v2.unified_story_engine import validate_story_shot

        shot = {
            "story_title": "The Telegraph Repair",
            "speech": "The station engineer repairs the loose connector.",
            "visual_prompt": "A station engineer repairing a telegraph connector.",
            "story_cast": [],
        }
        with self.assertRaisesRegex(CreativeReject, "human_actor_not_supported"):
            validate_story_shot(shot)

    def test_signal_seed_has_authored_scene_specific_visual_directions(self):
        import hashlib
        stories = {story["content_id"]: story for story in catalog()}
        key = "signal-seed"
        content_id = "rayvan-free-original-" + hashlib.sha256(key.encode()).hexdigest()[:16]
        beats = stories[content_id]["story_beats"]
        prompts = [beat.get("visual_prompt", "") for beat in beats]
        self.assertEqual(len(prompts), 4)
        self.assertEqual(len(set(prompts)), 4)
        for beat, prompt in zip(beats, prompts):
            self.assertGreaterEqual(len(prompt), 45)
            self.assertEqual(beat.get("visual_intent"), prompt)
            self.assertTrue(any(token in prompt.lower() for token in ("seed", "radio", "leaves", "map")))

    def test_animal_candidates_have_authored_scene_specific_visual_directions(self):
        import hashlib
        stories = {story["content_id"]: story for story in catalog()}
        keys = ("fox-bell-spring", "owl-vanishing-stars",
                "otter-stone-crossing", "rabbit-warm-spring")
        for key in keys:
            content_id = "rayvan-free-original-" + hashlib.sha256(key.encode()).hexdigest()[:16]
            beats = stories[content_id]["story_beats"]
            prompts = [beat.get("visual_prompt", "") for beat in beats]
            self.assertEqual(len(prompts), 4)
            self.assertEqual(len(set(prompts)), 4)
            for beat, prompt in zip(beats, prompts):
                self.assertGreaterEqual(len(prompt), 45)
                self.assertEqual(beat.get("visual_intent"), prompt)
                self.assertIn(beat["visual"], prompt.lower())



if __name__ == "__main__":
    unittest.main()
