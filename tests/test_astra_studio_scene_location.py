"""Offline Studio scene-location regression; no render, model, or publication."""
import json
import os
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from studio_renderer import make_plan
from astra_v2.visual_artifact_backdrop import analyze_story_scene


def shot(speech, visual, prompt=None, **extra):
    value = {"headline": "Story beat", "speech": speech,
             "visual": visual, "story_beat": "build", "label": ""}
    if prompt is not None:
        value["visual_prompt"] = prompt
    value.update(extra)
    return value


def planned(beats, **story_details):
    story = {"genre": "fiction", "content_id": "offline-location-test",
             "title": "The Owl and the Clock", "story_beats": beats,
             **story_details}
    snapshot = json.dumps(beats, sort_keys=True)
    # Exercise the REAL make_plan scene-selection logic, isolating unrelated
    # creative-format and actor/render side effects.
    with ExitStack() as patches:
        patches.enter_context(patch.dict(os.environ, {
            "ASTRA_UNIFIED_STORY_ENGINE": "0"}))
        patches.enter_context(patch(
            "studio_renderer.direct_story", side_effect=lambda story, rows: rows))
        patches.enter_context(patch(
            "creative_formats.choose_format", return_value={"name": "test"}))
        patches.enter_context(patch(
            "creative_formats.apply_format", side_effect=lambda rows, fmt: rows))
        patches.enter_context(patch(
            "astra_v2.pillow_duo_scene.scene_pair", return_value=()))
        patches.enter_context(patch(
            "astra_v2.pillow_duo_scene.infer_story_prop", return_value=None))
        patches.enter_context(patch(
            "astra_v2.directed_scene_contract.named_human_characters",
            return_value=()))
        patches.enter_context(patch(
            "studio_renderer.select_subject", return_value=None))
        patches.enter_context(patch(
            "studio_renderer.choose_action", return_value="idle"))
        patches.enter_context(patch(
            "astra_v2.prop_state_continuity.assign_prop_states",
            side_effect=lambda rows: rows))
        plan = make_plan(story)
    assert json.dumps(beats, sort_keys=True) == snapshot
    return plan


class StudioAuthoredSceneLocationTests(unittest.TestCase):
    def test_opening_visual_prompt_sets_real_scene_not_generic_visual_label(self):
        plan = planned([
            shot("The owl examines a strange ticking object.", "signal",
                 "An owl stands in a stone observatory with a brass clock."),
            shot("It turns the clock slowly in its wings.", "door",
                 "The owl examines its clock beside a wooden table."),
        ])
        self.assertEqual([s["story_environment"] for s in plan],
                         ["observatory", "observatory"])
        self.assertTrue(all(analyze_story_scene(s)["scene"] == "observatory"
                            for s in plan))

    def test_explicit_later_visual_location_overrides_opening_fallback(self):
        plan = planned([
            shot("An owl discovers the puzzle.", "signal",
                 "An owl stands inside the observatory."),
            shot("It follows the clue.", "forest",
                 "The owl walks through a flower garden."),
            shot("The owl examines the result.", "door",
                 "The owl watches the clock beside a table."),
        ])
        self.assertEqual([s["story_environment"] for s in plan],
                         ["observatory", "garden", "observatory"])
        self.assertEqual([analyze_story_scene(s)["scene"] for s in plan],
                         ["observatory", "garden", "observatory"])

    def test_explicit_beat_setting_is_authoritative_over_visual_prompt(self):
        plan = planned([
            shot("The owl continues thinking.", "signal",
                 "The owl is pictured on a harbor dock.",
                 story_environment="library"),
        ], story_environment="village")
        self.assertEqual(plan[0]["story_environment"], "library")
        self.assertEqual(analyze_story_scene(plan[0])["scene"], "library")

    def test_legacy_visual_label_still_supplies_opening_setting_when_prompt_missing(self):
        plan = planned([
            shot("The rabbit reads the warning.", "forest"),
            shot("The rabbit checks the evidence.", "signal"),
        ])
        self.assertEqual([s["story_environment"] for s in plan],
                         ["forest", "forest"])

    def test_later_unique_scene_can_supply_consistent_story_setting(self):
        plan = planned([
            shot("The owl discovers a strange object.", "signal",
                 "An owl stands beside stacked wooden crates."),
            shot("The owl checks the evidence.", "door",
                 "The owl examines a brass clock inside a railway station."),
            shot("The owl makes its choice.", "signal",
                 "The owl holds the clock beside a wooden table."),
        ])
        self.assertEqual([s.get("story_environment") for s in plan],
                         ["railway", "railway", "railway"])
        self.assertTrue(all(analyze_story_scene(s)["scene"] == "railway"
                            for s in plan))

    def test_unrecognized_setting_is_not_replaced_with_generic_meadow(self):
        plan = planned([
            shot("The owl finds a mysterious object.", "signal",
                 "An owl stands beside unusual wooden crates."),
            shot("It studies the object.", "door",
                 "The owl examines a brass device."),
        ])
        self.assertTrue(all("story_environment" not in s for s in plan))
        self.assertTrue(all(analyze_story_scene(s)["scene"] is None for s in plan))

    def test_conflicting_story_locations_do_not_leak_into_unresolved_beats(self):
        plan = planned([
            shot("The owl begins somewhere unknown.", "signal",
                 "An owl stands beside unusual wooden crates."),
            shot("The owl reaches the observatory.", "door",
                 "The owl stands inside an observatory."),
            shot("The owl travels to the garden.", "signal",
                 "The owl walks through a flower garden."),
        ])
        self.assertEqual([s.get("story_environment") for s in plan],
                         [None, "observatory", "garden"])
        self.assertEqual(analyze_story_scene(plan[0])["scene"], None)

    def test_british_harbour_spelling_resolves_to_harbor_scene(self):
        # Regression: forge stories author "harbour"; only US "harbor" was
        # recognised, so every shot failed background preflight and the
        # story was rejected as missing_backgrounds/scene_unresolved.
        plan = planned([
            shot("When the harbour tide drained away, every boat floated "
                 "higher instead of settling.", "otter"),
            shot("Mooring ropes tightened while the hulls hovered above "
                 "the empty harbour.", "otter"),
        ])
        self.assertEqual([s["story_environment"] for s in plan],
                         ["harbor", "harbor"])
        self.assertTrue(all(analyze_story_scene(s)["scene"] == "harbor"
                            for s in plan))

    def test_waterfall_opening_resolves_and_later_harbour_overrides(self):
        plan = planned([
            shot("Bubbles rose up the waterfall instead of falling.",
                 "otter"),
            shot("He noticed dark ink swirling in the plunge pool.",
                 "otter"),
            shot("Boats stayed safely inside the harbour that night.",
                 "otter"),
        ])
        self.assertEqual([s["story_environment"] for s in plan],
                         ["forest", "forest", "harbor"])

    def test_location_selection_is_not_editorial_or_publication_approval(self):
        plan = planned([shot("The owl looks around.", "signal",
                            "An owl inside the library.")])
        self.assertEqual(plan[0]["story_environment"], "library")
        self.assertFalse(any("approved_for_publication" in s or
                             "editorial_approval" in s for s in plan))


if __name__ == "__main__":
    unittest.main()
