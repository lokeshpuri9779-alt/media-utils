"""Review-queue artifacts are diagnostic, never approved visual evidence."""
import json
import tempfile
import unittest
from pathlib import Path

from astra_v2.artwork_gap_queue import build_repair_queue, save_repair_queue
from astra_v2.creative import authored_scene_repair_context, _bounded_story_art_context


class ArtworkGapQueueTests(unittest.TestCase):
    def test_bounded_story_priority_and_unapproved_provenance(self):
        items = [
            {"content_id": "story-b", "shot_count": 4, "missing_shots": [
                {"shot": 1, "reason": "scene_unresolved",
                 "authored_context": {"source_beat_found": True, "authored_fields": {
                     "visual_prompt": "An unfamiliar grassland with a wooden sign." * 20,
                     "speech": "The marker fell.", "untrusted": "ignored"}}}]},
            {"content_id": "story-a", "shot_count": 4, "missing_shots": [
                {"shot": 2, "reason": "no_matching_background", "scene": "railway",
                 "authored_context": {"source_beat_found": True, "authored_fields": {
                     "story_environment": "railway", "speech": "The train arrives."}}},
                {"shot": 3, "reason": "scene_unresolved",
                 "authored_context": {"source_beat_found": False}}]},
        ]
        result = build_repair_queue({"background_review_gaps": items}, lane=2)
        self.assertEqual(result["story_count"], 2)
        self.assertEqual(result["missing_shot_count"], 3)
        self.assertEqual(result["scene_unresolved_count"], 2)
        self.assertEqual(result["no_matching_background_count"], 1)
        self.assertEqual([i["content_id"] for i in result["items"]], ["story-a", "story-b"])
        self.assertEqual(result["items"][0]["missing_shots"][0]["scene"], "railway")
        excerpts = result["items"][1]["missing_shots"][0]["authored_context"]["authored_fields"]
        self.assertEqual(len(excerpts["visual_prompt"]), 160)
        self.assertNotIn("untrusted", excerpts)
        self.assertFalse(result["publication_approval"])
        self.assertEqual(result["semantic_quality"], "not_verified")
        self.assertFalse(result["automatic_scene_substitution"])
        self.assertFalse(result["automatic_image_generation"])

    def test_preserves_bounded_story_art_direction_for_later_review(self):
        story_context = {
            "content_id": "story-a", "title": "The Bell Tower",
            "visual_bible": {"fox": "russet fur, white chest", "owl": ["amber eyes"]},
            "story_cast": [{"name": "Fox", "appearance": "russet fur"}],
            "story_beats": [{"speech": "The fox enters the tower."}],
        }
        result = build_repair_queue({"background_review_gaps": [{
            "content_id": "story-a", "shot_count": 1, "story_context": story_context,
            "missing_shots": [{"shot": 1, "reason": "scene_unresolved"}],
        }]}, lane=0)
        self.assertEqual(result["items"][0]["story_context"], story_context)
        brief = result["items"][0]["missing_shots"][0]["review_brief"]
        self.assertEqual(brief["source_beat"], "The fox enters the tower.")
        self.assertEqual(brief["known_cast_names"], ["Fox"])
        self.assertEqual(brief["character_design_reference"]["fox"], "russet fur, white chest")
        self.assertFalse(brief["authored_visual_fields_present"]["scene_environment"])
        self.assertIn("the_narrated_action_is_visibly_depicted", brief["reviewer_must_confirm"])
        self.assertIn("unwritten_location_or_environment", brief["do_not_infer"])
        self.assertFalse(brief["publication_approval"])
        self.assertEqual(result["schema_version"], 2)
        self.assertFalse(result["publication_approval"])
        self.assertEqual(result["semantic_quality"], "not_verified")

    def test_nested_anthology_visual_bible_and_string_cast_reach_review_brief(self):
        story = {
            "content_id": "anthology-story",
            "title": "The Otter's Floating Library",
            "story_cast": ["river otter", "village librarian", "turtles"],
            "story_environment": "village river and floating library raft",
            "visual_bible": {
                "style": "cinematic warm 3D storybook adventure",
                "characters": {
                    "river otter": "chestnut-brown fur, cream muzzle, moss-green satchel",
                    "village librarian": "silver hair in a low bun, round spectacles, plum cardigan",
                    "turtles": "olive-green river turtles with patterned shells",
                },
                "continuity": "The same timber library raft and sealed lantern boxes recur.",
            },
            "story_beats": [{
                "speech": "The otter asks turtles to guide the raft.",
                "scene_environment": "shallow river crossing beside the raft",
                "visual_prompt": "The same chestnut otter asks olive-green turtles to line up across the shallow river and guide the timber library raft.",
            }],
        }
        result = build_repair_queue({"background_review_gaps": [{
            "content_id": "anthology-story", "story_context": story,
            "missing_shots": [{"shot": 1, "reason": "scene_unresolved"}],
        }]}, lane=0)
        brief = result["items"][0]["missing_shots"][0]["review_brief"]
        self.assertEqual(brief["known_cast_names"],
                         ["river otter", "village librarian", "turtles"])
        self.assertEqual(brief["character_design_reference"]["river otter"],
                         "chestnut-brown fur, cream muzzle, moss-green satchel")
        self.assertEqual(brief["visual_style_reference"],
                         "cinematic warm 3D storybook adventure")
        self.assertIn("timber library raft", brief["continuity_reference"])
        self.assertIn("line up across the shallow river", brief["scene_visual_prompt"])
        self.assertTrue(brief["authored_visual_fields_present"]["visible_action"])
        self.assertFalse(brief["publication_approval"])
        self.assertEqual(result["semantic_quality"], "not_verified")

    def test_bounded_context_preserves_nested_anthology_visual_bible_and_string_cast(self):
        story = {
            "content_id": "anthology-story",
            "story_cast": ["river otter", "village librarian", "turtles"],
            "visual_bible": {
                "style": "cinematic warm 3D storybook adventure",
                "characters": {
                    "river otter": "chestnut-brown fur, cream muzzle, moss-green satchel",
                    "village librarian": "silver hair in a low bun, round spectacles, plum cardigan",
                    "turtles": "olive-green river turtles with patterned shells",
                },
                "continuity": "The same timber library raft and sealed lantern boxes recur.",
            },
            "story_beats": [{
                "speech": "The otter asks turtles to guide the raft.",
                "visual_prompt": "The same chestnut otter asks olive-green turtles to guide the timber library raft.",
            }],
        }
        bounded = _bounded_story_art_context(story)
        self.assertEqual(bounded["story_cast"], story["story_cast"])
        self.assertEqual(bounded["visual_bible"]["characters"],
                         story["visual_bible"]["characters"])
        self.assertEqual(bounded["visual_bible"]["style"], story["visual_bible"]["style"])
        self.assertEqual(bounded["visual_bible"]["continuity"],
                         story["visual_bible"]["continuity"])
        self.assertEqual(bounded["story_beats"][0]["visual_prompt"],
                         story["story_beats"][0]["visual_prompt"])

    def test_story_level_environment_is_exposed_as_review_default_not_shot_fact(self):
        story = {
            "content_id": "story-harbor",
            "story_environment": "harbor",
            "story_beats": [{"speech": "The fox finds a lantern beside the dock."}],
        }
        result = build_repair_queue({"background_review_gaps": [{
            "content_id": "story-harbor", "story_context": story,
            "missing_shots": [{"shot": 1, "reason": "scene_unresolved"}],
        }]}, lane=0)
        brief = result["items"][0]["missing_shots"][0]["review_brief"]
        fields = brief["authored_visual_fields_present"]
        self.assertTrue(fields["scene_environment"])
        self.assertEqual(fields["scene_environment_source"], "story_level_default")
        self.assertEqual(fields["story_level_environment"], "harbor")
        self.assertFalse(brief["publication_approval"])
        self.assertEqual(result["semantic_quality"], "not_verified")

    def test_resolves_scene_id_only_from_exact_original_story_beat(self):
        story = {
            "content_id": "story-exact",
            "story_beats": [
                {"speech": "The fox finds the brass key."},
                {"speech": "The owl turns the key in the old clock."},
            ],
        }
        selection = {"background_review_gaps": [{
            "content_id": "story-exact", "story_context": story,
            "missing_shots": [{
                "shot": 2, "reason": "scene_unresolved",
                "authored_context": {
                    "source_beat_found": True,
                    "authored_fields": {"speech": "The owl turns the key in the old clock."},
                },
            }],
        }]}
        row = build_repair_queue(selection, lane=0)["items"][0]["missing_shots"][0]
        self.assertEqual(row["scene_id"], "002")
        self.assertEqual(row["scene_id_source"], "verified_story_beat_ordinal")

    def test_long_authored_speech_keeps_exact_scene_identity(self):
        # Production background-gap reports retain up to 500 characters of
        # source narration. The matching authored excerpt must retain the same
        # bounded text; a 160-character excerpt cannot prove the exact beat.
        speech = (
            "The river otter studied the stones beside the shallow stream. "
            "Each morning it added one more stone, but the line always ended "
            "before the opposite bank. After watching the current, the otter "
            "noticed leaves gathering beside a fallen branch and understood "
            "that the stones marked the safest route rather than a bridge."
        )
        story = {
            "content_id": "long-story",
            "title": "The Otter and the Quiet Route",
            "genre": "fiction",
            "story_beats": [{"speech": speech, "visual_prompt": "An otter studies stones."}],
        }
        story_context = _bounded_story_art_context(story)
        authored = authored_scene_repair_context(story, 1)
        self.assertGreater(len(authored["authored_fields"]["speech"]), 160)
        result = build_repair_queue({"background_review_gaps": [{
            "content_id": "long-story",
            "story_context": story_context,
            "missing_shots": [{
                "shot": 1, "reason": "scene_unresolved",
                "authored_context": authored,
            }],
        }]}, lane=0)
        row = result["items"][0]["missing_shots"][0]
        self.assertEqual(row["scene_id"], "001")
        self.assertEqual(row["scene_id_source"], "verified_story_beat_ordinal")

    def test_scene_id_resolution_fails_closed_on_mismatch_or_untrusted_source(self):
        base = {
            "content_id": "story-exact",
            "story_context": {
                "content_id": "story-exact",
                "story_beats": [{"speech": "The fox finds the brass key."}],
            },
            "missing_shots": [{
                "shot": 1, "reason": "scene_unresolved",
                "authored_context": {
                    "source_beat_found": True,
                    "authored_fields": {"speech": "A different event happens."},
                },
            }],
        }
        row = build_repair_queue({"background_review_gaps": [base]}, lane=0)["items"][0]["missing_shots"][0]
        self.assertNotIn("scene_id", row)

        wrong_story = json.loads(json.dumps(base))
        wrong_story["story_context"]["content_id"] = "another-story"
        row = build_repair_queue({"background_review_gaps": [wrong_story]}, lane=0)["items"][0]["missing_shots"][0]
        self.assertNotIn("scene_id", row)

        unverified = json.loads(json.dumps(base))
        unverified["missing_shots"][0]["authored_context"]["source_beat_found"] = False
        row = build_repair_queue({"background_review_gaps": [unverified]}, lane=0)["items"][0]["missing_shots"][0]
        self.assertNotIn("scene_id", row)

    def test_no_gaps_create_no_artifact(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertIsNone(save_repair_queue({"background_review_gaps": []},
                                                 lane=1, directory=root))
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_writes_lane_report_atomically_and_without_publication(self):
        selection = {"background_review_gaps": [
            {"content_id": "candidate-7", "shot_count": 1,
             "missing_shots": [{"shot": 1, "reason": "scene_unresolved",
                               "authored_context": {"source_beat_found": True,
                                                   "authored_fields": {"visual": "grassland"}}}]},
        ]}
        with tempfile.TemporaryDirectory() as root:
            result = save_repair_queue(selection, lane=3, directory=root)
            output = Path(result["path"])
            self.assertEqual(output.name, "lane-3.json")
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["items"][0]["missing_shots"][0]["authored_context"]
                             ["authored_fields"]["visual"], "grassland")
            self.assertEqual(result["story_count"], 1)
            self.assertFalse(report["publication_approval"])
            self.assertFalse((Path(root) / ".lane-3.json.tmp").exists())

    def test_invalid_shot_numbers_and_lane_never_approve(self):
        with self.assertRaises(ValueError):
            build_repair_queue({"background_review_gaps": [{"content_id": "a"}]}, lane=True)
        invalid = {"background_review_gaps": [
            {"content_id": "s", "missing_shots": [
                {"shot": False, "reason": "scene_unresolved"}]}]}
        self.assertIsNone(build_repair_queue(invalid, lane=0))
        self.assertIsNone(build_repair_queue({}, lane=0))


    def test_preserves_renderer_issue_scene_identity_and_issue_count(self):
        selection = {"background_review_gaps": [{
            "content_id": "renderer-rejected-story",
            "shot_count": 3,
            "story_context": {"title": "The Signal Bell"},
            "missing_shots": [{
                "shot": 2,
                "scene_id": "signal-bell-scene-2",
                "reason": "scene_unresolved",
                "renderer_issue": "signal_graphic_does_not_depict_narrated_event",
                "authored_context": {
                    "source_beat_found": True,
                    "authored_fields": {"speech": "The bell rings twice."},
                },
            }],
        }]}
        result = build_repair_queue(selection, lane=1)
        self.assertEqual(result["renderer_issue_count"], 1)
        row = result["items"][0]["missing_shots"][0]
        self.assertEqual(row["scene_id"], "signal-bell-scene-2")
        self.assertEqual(row["renderer_issue"],
                         "signal_graphic_does_not_depict_narrated_event")
        self.assertFalse(result["publication_approval"])
        self.assertEqual(result["semantic_quality"], "not_verified")

    def test_archive_hook_and_upload_stay_optional_and_separate(self):
        root = Path(__file__).resolve().parents[1]
        creative = (root / "astra_v2/creative.py").read_text(encoding="utf-8")
        preload = (root / ".github/workflows/astra-v2-preload.yml").read_text(encoding="utf-8")
        self.assertIn('ASTRA_ARTWORK_GAP_REPORT", "0") != "1"', creative)
        self.assertEqual(creative.count("archive_background_review_gaps(selection)"), 3)
        self.assertIn("ASTRA_ARTWORK_GAP_REPORT: '1'", preload)
        self.assertIn("astra-artwork-gaps-", preload)
        self.assertIn("if-no-files-found: ignore", preload)
        self.assertIn("if: steps.render.outputs.content_id != ''", preload)
        self.assertIn("fiction_compositor_coverage_rejection(story, rendered)", creative)


if __name__ == "__main__":
    unittest.main()
