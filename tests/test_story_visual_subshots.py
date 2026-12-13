"""Sentence-synchronized multi-shot expansion for explicitly authored Shorts."""
import unittest
from unittest.mock import patch

from PIL import Image
from studio_renderer import (
    draw_visual, expand_story_visual_subshots, make_plan, narration_segments,
)
from astra_v2.original_stories import catalog


class StoryVisualSubshotTests(unittest.TestCase):
    def setUp(self):
        self.beats = [
            "At dusk, Neri heard a bell. No boats moved across the quiet harbor. "
            "The sound stopped whenever the wind turned. Neri watched the water "
            "from stone steps. A long wave entered the narrow inlet. "
            "Then the bell rang once again.",
            "The same note followed every passing swell. Floating leaves gathered "
            "behind the harbor wall. Neri traced their circular movement. "
            "The current bent around the breakwater stones. Each wave carried "
            "the bell farther inland. The pattern pointed toward the outer rocks.",
            "Beyond the marker, a buoy drifted. Its brass bell swung above water. "
            "The current pulled it toward the rocks. A second wave pushed it back "
            "again. Neri stayed on the stone ledge. He watched until the tide "
            "began easing.",
            "At sunrise, the buoy settled beside the marker. Its bell answered "
            "each changing current. The sound showed boats the calmer channel. "
            "Returning vessels followed safer water home. Neri curled beside the "
            "warm harbor steps. The morning tide grew quiet.",
        ]
        self.story = {
            "genre": "fiction",
            "content_id": "rayvan-original-harborbell-v1",
            "visual_subshots_per_beat": 6,
            "story_beats": [{} for _ in self.beats],
        }
        self.plan = [
            {
                "speech": speech,
                "visual": "otter",
                "visual_intent": speech,
                "visual_prompt": "Neri the otter at the harbor",
                "headline": "THE HARBOR BELL",
                "min_duration": 2.1,
            }
            for speech in self.beats
        ]

    def test_four_authored_beats_expand_to_24_sentence_synced_shots(self):
        shots = expand_story_visual_subshots(self.plan, self.story)
        self.assertEqual(len(shots), 24)
        self.assertEqual(
            [shot["speech"] for shot in shots],
            [sentence for beat in self.beats for sentence in narration_segments(beat)],
        )
        self.assertEqual(len({shot["scene_id"] for shot in shots}), 24)
        self.assertTrue(all(shot["performance_short"] for shot in shots))
        self.assertTrue(all(shot["min_duration"] == 2.1 for shot in shots))
        self.assertTrue(all(shot["visual_subshot_count"] == 6 for shot in shots))
        self.assertEqual(
            {shot["director_camera"] for shot in shots},
            {"push", "track", "drift"},
        )
        self.assertGreater(sum(shot["min_duration"] for shot in shots), 50)

    def test_harbor_story_routes_through_studio_as_24_watermark_free_shots(self):
        story = next(s for s in catalog()
                     if s["content_id"] == "rayvan-original-harborbell-v1")
        shots = make_plan(story)
        self.assertEqual(len(shots), 24)
        self.assertTrue(all(shot["performance_short"] for shot in shots))
        self.assertTrue(all(shot["min_duration"] == 2.1 for shot in shots))
        self.assertTrue(all(shot["format_brand"] == "none" for shot in shots))
        self.assertTrue(all(shot["story_environment"] == "harbor" for shot in shots))
        self.assertEqual(len({shot["scene_id"] for shot in shots}), 24)

    def test_approved_background_is_composited_behind_procedural_subject(self):
        image = Image.new("RGB", (1080, 1920), (0, 0, 0))
        scene = {
            "visual": "otter",
            "story_subject": "otter",
            "story_action": "idle",
            "artwork_manifest_path": "fixture-manifest.json",
            "artwork_asset_id": "harbor-background-1",
            "artwork_asset_category": "background",
        }
        with patch("studio_renderer.draw_asset_for_scene", return_value=True) as draw_asset, \\
             patch("studio_renderer.draw_subject", return_value=True) as draw_subject, \\
             patch("studio_renderer.draw_interaction_prop") as draw_prop:
            draw_visual(image, scene, 0.0, 0.0, (255, 255, 255))
        draw_asset.assert_called_once()
        draw_subject.assert_called_once()
        draw_prop.assert_called_once()

    def test_non_opted_in_story_is_left_unchanged(self):
        story = dict(self.story)
        story.pop("visual_subshots_per_beat")
        self.assertIs(expand_story_visual_subshots(self.plan, story), self.plan)

    def test_wrong_sentence_count_fails_closed(self):
        plan = [dict(shot) for shot in self.plan]
        plan[0]["speech"] = "Only one sentence."
        with self.assertRaisesRegex(ValueError, "sentence_synchronized"):
            expand_story_visual_subshots(plan, self.story)


if __name__ == "__main__":
    unittest.main()
