"""Regression checks for opt-in visual-artifact backdrop integration."""
import unittest
from PIL import Image
from astra_v2.visual_artifact_backdrop import choose_scene, apply_backdrop


class ArtifactBackdropTests(unittest.TestCase):
    def test_unified_scene_analysis_reports_source_and_gaps(self):
        from astra_v2.visual_artifact_backdrop import analyze_story_scene
        result = analyze_story_scene({"story_environment": "rainforest",
                                      "visual": "city", "speech": "ocean"})
        self.assertEqual(result, {"scene": "forest",
                                  "source_field": "story_environment",
                                  "matched_term": "rainforest",
                                  "needs_background": False})
        missing = analyze_story_scene({"visual": "an unknown dimension"})
        self.assertEqual(missing["scene"], None)
        self.assertTrue(missing["needs_background"])

    def test_unified_analysis_ignores_nontext_fields(self):
        from astra_v2.visual_artifact_backdrop import analyze_story_scene
        self.assertEqual(analyze_story_scene({"visual": ["forest"],
                                               "speech": "museum"})["scene"], "museum")

    def test_known_story_locations(self):
        for term, expected in (
            ("The lighthouse keeper", "lighthouse"),
            ("A mystery inside the museum", "museum"),
            ("The train station signal", "railway"),
            ("A fox in the forest", "forest"),
            ("Underwater rescue", "underwater"),
        ):
            with self.subTest(term=term):
                self.assertEqual(choose_scene({"speech": term}), expected)

    def test_story_specific_location_aliases_resolve_without_generic_fallback(self):
        cases = (
            ("A bell rang inside the abandoned clock tower.", "city"),
            ("A pigeon watched the railway station clock ring twelve.", "railway"),
            ("The research submarine followed sonar beneath the reef.", "underwater"),
            ("The historian crossed the old market square.", "city"),
            ("The night clerk entered the empty hotel room.", "city"),
        )
        for prompt, expected in cases:
            with self.subTest(prompt=prompt):
                self.assertEqual(choose_scene({"speech": prompt}), expected)

    def test_storyboard_visual_terms_match_space_artwork(self):
        for visual in ("orbit", "galaxy", "cosmos", "astronaut", "planet"):
            with self.subTest(visual=visual):
                self.assertEqual(choose_scene({"visual": visual}), "space")

    def test_explicit_scene_beats_storyboard_and_narration(self):
        shot = {
            "story_environment": "forest",
            "visual_prompt": "planet",
            "visual": "orbit",
            "speech": "The astronaut visits a city",
        }
        self.assertEqual(choose_scene(shot), "forest")

    def test_explicit_common_environments_resolve_to_matching_scene_families(self):
        cases = (
            ("A terrier rests beside a mossy tree root.", "forest"),
            ("The animals return to a wooden cabin.", "village"),
            ("A snowy winter cabin glows at night.", "snowfield"),
            ("A team gathers on a neighborhood lawn.", "garden"),
            ("A rabbit crosses a flower-filled meadow.", "garden"),
            ("A fox looks down into a deep gorge.", "mountain"),
            ("A cat waits beside the park gate.", "garden"),
        )
        for prompt, expected in cases:
            with self.subTest(prompt=prompt):
                self.assertEqual(choose_scene({"visual_prompt": prompt}), expected)

    def test_longer_explicit_environment_phrase_wins_over_generic_cabin(self):
        from astra_v2.visual_artifact_backdrop import analyze_story_scene
        result = analyze_story_scene({
            "visual_prompt": "Inside a snowy winter cabin, two friends share a book."
        })
        self.assertEqual(result["scene"], "snowfield")
        self.assertEqual(result["matched_term"], "winter cabin")

    def test_unknown_storyboard_visual_does_not_guess(self):
        self.assertIsNone(choose_scene({"visual": "an unexpected discovery"}))

    def test_all_supported_environments_resolve_from_visual(self):
        from astra_v2.visual_artifact_library import SCENES
        for scene in SCENES:
            with self.subTest(scene=scene):
                self.assertEqual(choose_scene({"visual": scene}), scene)

    def test_visual_prompt_and_visual_field_priority(self):
        self.assertEqual(choose_scene({
            "visual_prompt": "forest", "visual": "space", "speech": "city"
        }), "forest")
        # A legacy visual token is an asset category, not necessarily the
        # story's setting. Narrated settings must win when they are explicit.
        self.assertEqual(choose_scene({
            "visual": "underwater", "speech": "city"
        }), "city")

    def test_generic_visual_asset_tags_do_not_override_story_setting(self):
        examples = [
            ({"visual": "planet", "speech": "They met at the old observatory."},
             "observatory"),
            ({"visual": "ship", "speech": "The village stage flooded before the festival."},
             "village"),
            ({"visual": "planet", "speech": "The witch promised rain for the harvest festival."},
             "village"),
            ({"visual": "ship", "headline": "THE TRAIN WENT THE WRONG WAY",
              "speech": "Each friend boarded a different train."}, "railway"),
        ]
        for shot, expected in examples:
            with self.subTest(shot=shot):
                self.assertEqual(choose_scene(shot), expected)

    def test_expanded_environment_synonyms(self):
        examples = {
            "rainforest": "forest", "jungle": "forest",
            "marina": "harbor", "seaport": "harbor",
            "skyscraper": "city", "metropolis": "city",
            "reef": "underwater", "seabed": "underwater",
            "glacier": "snowfield", "blizzard": "snowfield",
            "fortress": "castle", "citadel": "castle",
            "planetarium": "observatory", "grotto": "cave",
            "botanical garden": "garden", "archipelago": "island",
            "exhibition hall": "museum", "repair shop": "workshop",
            "railroad": "railway", "hamlet": "village",
        }
        for phrase, expected in examples.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(choose_scene({"visual": phrase}), expected)

    def test_authored_story_settings_cover_common_stage_river_and_hillside_phrases(self):
        cases = (
            ("At the riverside festival, the rabbit saw a paper moon float away.", "harbor"),
            ("The otter entered the river race with a paper boat.", "harbor"),
            ("The mouse entered the hillside tunnel carrying a lantern.", "mountain"),
            ("The dog challenged the fox on the hillside running track.", "city"),
            ("The cat opened the costume box at the concert hall.", "city"),
            ("The rabbit opened a music box on the festival stage.", "village"),
            ("The cat took the trays from the bakery.", "village"),
        )
        for prompt, expected in cases:
            with self.subTest(prompt=prompt):
                self.assertEqual(choose_scene({"speech": prompt}), expected)

    def test_scene_words_require_word_boundaries(self):
        self.assertIsNone(choose_scene({"visual": "the stationmaster"}))
        self.assertIsNone(choose_scene({"visual": "the icebreaker" }))

    def test_unknown_scene_does_not_add_unrelated_art(self):
        image = Image.new("RGB", (1080, 1920), (10, 20, 30))
        self.assertIs(apply_backdrop(image, {"speech": "A surprising discovery"}, "story"), image)
        self.assertEqual(image.getpixel((500, 500)), (10, 20, 30))

    def test_scene_is_deterministic_and_changes_pixels(self):
        shot = {"story_environment": "forest"}
        def draw():
            image = Image.new("RGB", (1080, 1920), (10, 20, 30))
            return apply_backdrop(image, shot, "unique-story-id")
        first, second = draw(), draw()
        self.assertEqual(first.tobytes(), second.tobytes())
        self.assertNotEqual(first.tobytes(), Image.new("RGB", (1080, 1920), (10, 20, 30)).tobytes())
        self.assertEqual(first.getpixel((500, 1500)), (10, 20, 30))

    def test_story_identity_changes_composition(self):
        shot = {"story_environment": "city"}
        a = apply_backdrop(Image.new("RGB", (1080, 1920)), shot, "story-alpha")
        b = apply_backdrop(Image.new("RGB", (1080, 1920)), shot, "story-beta")
        self.assertNotEqual(a.tobytes(), b.tobytes())

    def test_authored_setting_overrides_incidental_narration(self):
        shot = {"story_environment": "forest", "speech": "The museum guide remembers the city"}
        self.assertEqual(choose_scene(shot), "forest")

    def test_no_pixels_change_in_caption_region(self):
        base = Image.new("RGB", (1080, 1920), (15, 25, 35))
        rendered = apply_backdrop(base.copy(), {"story_environment": "city"}, "scene")
        self.assertEqual(rendered.crop((0, 1100, 1080, 1920)).tobytes(),
                         base.crop((0, 1100, 1080, 1920)).tobytes())

    def test_every_supported_scene_has_a_distinct_backdrop(self):
        import hashlib
        from astra_v2.visual_artifact_library import SCENES
        seen = set()
        for scene in SCENES:
            with self.subTest(scene=scene):
                self.assertEqual(choose_scene({"story_environment": scene}), scene)
                image = Image.new("RGB", (1080, 1920), (10, 20, 30))
                rendered = apply_backdrop(image, {"story_environment": scene}, "stable-id")
                digest = hashlib.sha256(rendered.tobytes()).hexdigest()
                self.assertNotIn(digest, seen)
                seen.add(digest)

    def test_invalid_dimensions_fail_closed(self):
        with self.assertRaises(ValueError):
            apply_backdrop(Image.new("RGB", (540, 720)), {"speech": "forest"}, "id")


    def test_single_visual_bible_location_can_resolve_shared_backdrop(self):
        from astra_v2.visual_artifact_backdrop import infer_consistent_story_scene
        story = {
            "visual_bible": {
                "locations": {
                    "MarketSquare": "A bustling cobblestone town square lined with striped canvas awnings and wooden vendor stalls."
                }
            },
            "story_beats": [
                {"visual_prompt": "A brass launcher sits beside the inventor."},
                {"visual_prompt": "Tomatoes fly above the crowd."},
            ],
        }
        self.assertEqual(infer_consistent_story_scene(story), "city")

    def test_conflicting_visual_bible_locations_do_not_guess_shared_scene(self):
        from astra_v2.visual_artifact_backdrop import infer_consistent_story_scene
        story = {
            "visual_bible": {
                "locations": {
                    "ridge": "A steep alpine mountain ridge with deep snow.",
                    "harbor": "A busy harbor with ships and a long wooden pier.",
                }
            },
            "story_beats": [
                {"visual_prompt": "A mysterious signal flashes in the distance."},
                {"visual_prompt": "The rescuer checks a handheld device."},
            ],
        }
        self.assertIsNone(infer_consistent_story_scene(story))

    def test_archive_story_resolves_to_verified_library_background(self):
        from astra_v2.visual_artifact_backdrop import (
            analyze_story_scene, infer_consistent_story_scene,
        )
        beats = [
            {"visual_prompt": "book: A mouse librarian found fresh pages turning inside a sealed archive every night after closing time."},
            {"visual_prompt": "door: She checked the window and door, yet a soft flutter returned whenever the room became quiet."},
            {"visual_prompt": "book: She held a ribbon near the shelves and traced the breeze to a loose panel covering an old air shaft."},
            {"visual_prompt": "book: The mouse repaired the panel and reopened the archive, where the gentle airflow kept the fragile pages dry."},
        ]
        self.assertEqual(analyze_story_scene(beats[0])["scene"], "library")
        self.assertEqual(analyze_story_scene(beats[2])["scene"], "library")
        self.assertEqual(analyze_story_scene(beats[3])["scene"], "library")
        shared_scene = infer_consistent_story_scene({"story_beats": beats})
        self.assertEqual(shared_scene, "library")
        # The door-only beat inherits the confirmed story setting; it does
        # not invent a scene from its generic visual tag.
        self.assertIsNone(analyze_story_scene(beats[1])["scene"])
        for beat in beats:
            self.assertEqual(analyze_story_scene(beat)["scene"] or shared_scene, "library")
        self.assertIsNone(choose_scene({"visual": "book"}))


if __name__ == "__main__":
    unittest.main()
