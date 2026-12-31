"""Independent artwork review packet tests; no approval or publication side effects."""
import json
import tempfile
import unittest
from pathlib import Path

from astra_v2.artwork_gap_review_packet import build_packet, write_packet


def source_report():
    return {
        "schema_version": 2,
        "report_type": "fiction_scene_artwork_repair_queue",
        "lane": 2,
        "publication_approval": False,
        "semantic_quality": "not_verified",
        "automatic_image_generation": False,
        "automatic_scene_substitution": False,
        "items": [{
            "content_id": "fox-clock-story",
            "story_context": {"title": "The Fox and the Clock",
                              "story_cast": [{"name": "Fox"}]},
            "missing_shots": [{
                "shot": 2, "scene_id": "fox-clock-002",
                "reason": "scene_unresolved",
                "renderer_issue": "unsupported_simultaneous_prop_motion_requires_scene_art",
                "authored_context": {"source_beat_found": True, "authored_fields": {
                    "speech": "The fox turns the brass key.",
                    "story_subject": "fox", "story_prop": "brass key",
                    "story_action": "turn_key", "untrusted": "ignore"}},
                "review_brief": {
                    "known_cast_names": ["Fox"],
                    "character_design_reference": {"Fox": "russet fur"},
                    "scene_visual_prompt": "The fox turns the brass key in the old clock.",
                    "visual_style_reference": "Warm cinematic storybook illustration.",
                    "continuity_reference": "The same brass key and clock face recur.",
                    "do_not_infer": ["unwritten location"],
                },
            }],
        }],
    }


class ArtworkGapReviewPacketTests(unittest.TestCase):
    def test_packet_binds_scene_and_starts_unapproved(self):
        packet = build_packet(source_report())
        self.assertEqual(packet["task_count"], 1)
        task = packet["tasks"][0]
        self.assertEqual(task["content_id"], "fox-clock-story")
        self.assertEqual(task["scene_id"], "fox-clock-002")
        self.assertEqual(task["scene_identity_status"], "bound")
        self.assertEqual(task["scene_identity_source"], "gap_report")
        self.assertEqual(task["authored_fields"]["story_prop"], "brass key")
        self.assertNotIn("untrusted", task["authored_fields"])
        self.assertEqual(task["known_cast_names"], ["Fox"])
        self.assertEqual(task["scene_visual_prompt"],
                         "The fox turns the brass key in the old clock.")
        self.assertEqual(task["visual_style_reference"],
                         "Warm cinematic storybook illustration.")
        self.assertEqual(task["continuity_reference"],
                         "The same brass key and clock face recur.")
        self.assertFalse(task["independent_review"]["approved"])
        self.assertFalse(task["independent_review"]["semantic_match"])
        self.assertFalse(task["independent_review"]["character_continuity"])
        self.assertFalse(task["archive_eligible"])
        self.assertFalse(packet["publication_approval"])
        self.assertFalse(packet["automatic_approval"])
        self.assertFalse(packet["publication_triggered"])

    def test_prepares_exact_scene_prompt_without_submitting_or_approving_art(self):
        report = source_report()
        item = report["items"][0]
        item["story_context"].update({
            "content_id": "fox-clock-story",
            "visual_bible": {
                "style": "warm painted storybook illustration",
                "characters": {"Fox": "russet fox with a cream muzzle"},
                "objects": {"brass key": "small aged brass key"},
                "locations": {"clock room": "old wooden clock room"},
            },
            "story_beats": [
                {"speech": "The fox checks the clock.",
                 "visual_prompt": "The russet fox studies the old clock face."},
                {"speech": "The fox turns the brass key.",
                 "visual_prompt": "The russet fox turns the small brass key in the old clock."},
            ],
        })
        task = build_packet(report)["tasks"][0]
        request = task["illustration_request"]
        self.assertEqual(request["status"], "prepared_not_submitted")
        self.assertEqual(request["review_scene_id"], "fox-clock-002")
        self.assertEqual(request["source_scene_ordinal"], "002")
        self.assertIn("The russet fox turns the small brass key", request["prompt"])
        self.assertIn("warm painted storybook illustration", request["prompt"])
        self.assertIn("russet fox with a cream muzzle", request["prompt"])
        self.assertEqual(request["continuity_status"], "not_verified")
        self.assertFalse(request["provider_submitted"])
        self.assertFalse(request["asset_generated"])
        self.assertFalse(task["independent_review"]["approved"])
        self.assertFalse(task["archive_eligible"])

    def test_prompt_is_not_prepared_when_source_beat_is_unverified_or_mismatched(self):
        report = source_report()
        item = report["items"][0]
        item["story_context"].update({
            "content_id": "fox-clock-story",
            "visual_bible": {"style": "storybook"},
            "story_beats": [
                {"speech": "A different sentence.", "visual_prompt": "A fox turns a key."},
                {"speech": "The fox turns the brass key.",
                 "visual_prompt": "The fox turns the brass key in the clock."},
            ],
        })
        task = build_packet(report)["tasks"][0]
        self.assertEqual(task["illustration_request"]["status"], "not_prepared")
        self.assertEqual(task["illustration_request"]["reason"], "source_beat_text_mismatch")
        self.assertNotIn("prompt", task["illustration_request"])

        item["missing_shots"][0]["authored_context"]["source_beat_found"] = False
        task = build_packet(report)["tasks"][0]
        self.assertEqual(task["illustration_request"]["reason"], "source_beat_unverified")
        self.assertNotIn("prompt", task["illustration_request"])

    def test_prompt_is_not_prepared_when_authored_visual_direction_differs(self):
        report = source_report()
        item = report["items"][0]
        item["story_context"].update({
            "content_id": "fox-clock-story",
            "visual_bible": {"style": "storybook"},
            "story_beats": [
                {"speech": "The fox checks the clock.",
                 "visual_prompt": "The fox checks the clock."},
                {"speech": "The fox turns the brass key.",
                 "visual_prompt": "The fox turns the brass key in the clock."},
            ],
        })
        item["missing_shots"][0]["authored_context"]["authored_fields"]["visual_prompt"] = (
            "A fox walks away from the clock."
        )
        request = build_packet(report)["tasks"][0]["illustration_request"]
        self.assertEqual(request["status"], "not_prepared")
        self.assertEqual(request["reason"], "source_visual_prompt_mismatch")
        self.assertNotIn("prompt", request)

    def test_accepts_full_length_truncated_source_visual_prompt_excerpt(self):
        report = source_report()
        item = report["items"][0]
        full_prompt = (
            "The russet fox turns the small brass key in the old clock while "
            "the pendulum swings behind him; keep the same warm amber clock room "
            "and show the key clearly in the fox's paw."
        )
        item["story_context"].update({
            "content_id": "fox-clock-story",
            "visual_bible": {"style": "warm painted storybook illustration"},
            "story_beats": [
                {"speech": "The fox checks the clock.",
                 "visual_prompt": "The fox studies the old clock."},
                {"speech": "The fox turns the brass key.",
                 "visual_prompt": full_prompt},
            ],
        })
        item["missing_shots"][0]["authored_context"]["authored_fields"]["visual_prompt"] = (
            full_prompt[:160]
        )
        request = build_packet(report)["tasks"][0]["illustration_request"]
        self.assertEqual(request["status"], "prepared_not_submitted")
        self.assertIn("show the key clearly", request["prompt"])
        self.assertFalse(request["provider_submitted"])
        self.assertFalse(request["asset_generated"])

    def test_prompt_builder_failure_is_reported_without_inventing_direction(self):
        report = source_report()
        item = report["items"][0]
        item["story_context"].update({
            "content_id": "fox-clock-story",
            "visual_bible": {},
            "story_beats": [
                {"speech": "The fox checks the clock.",
                 "visual_prompt": "The fox checks the clock."},
                {"speech": "The fox turns the brass key.",
                 "visual_prompt": "The fox turns the brass key."},
            ],
        })
        task = build_packet(report)["tasks"][0]
        self.assertEqual(task["illustration_request"]["status"], "not_prepared")
        self.assertEqual(task["illustration_request"]["reason"],
                         "art_direction_missing_visual_bible")
        self.assertNotIn("prompt", task["illustration_request"])

    def test_missing_visual_bible_becomes_explicit_human_completion_checklist(self):
        report = source_report()
        task = build_packet(report)["tasks"][0]
        readiness = task["art_direction_readiness"]
        self.assertEqual(readiness["status"], "human_input_required")
        self.assertIn("human_authored_visual_style", readiness["missing_inputs"])
        self.assertIn("human_authored_character_designs", readiness["missing_inputs"])
        self.assertEqual(readiness["source_evidence"]["story_cast_names"], ["Fox"])
        self.assertEqual(readiness["human_completion"]["character_designs"], {"Fox": ""})
        self.assertEqual(readiness["human_completion"]["visual_style_description"], "")
        self.assertEqual(readiness["proposal_status"], "not_proposed")
        self.assertEqual(readiness["visual_direction_scope"], "per_story")
        self.assertFalse(readiness["global_style_lock"])
        self.assertFalse(readiness["automatic_generation"])
        self.assertFalse(readiness["automatic_approval"])
        self.assertFalse(readiness["publication_approval"])

    def test_existing_visual_bible_evidence_is_reported_without_new_requirements(self):
        report = source_report()
        context = report["items"][0]["story_context"]
        context["visual_bible"] = {
            "style": "Warm storybook illustration",
            "characters": {"Fox": "Russet fox with cream muzzle"},
        }
        report["items"][0]["missing_shots"][0]["authored_context"]["authored_fields"]["visual_prompt"] = (
            "The fox turns the brass key in the old clock."
        )
        task = build_packet(report)["tasks"][0]
        readiness = task["art_direction_readiness"]
        self.assertEqual(readiness["status"], "source_evidence_complete")
        self.assertEqual(readiness["missing_inputs"], [])
        self.assertEqual(readiness["source_evidence"]["existing_visual_style"],
                         "Warm storybook illustration")
        self.assertEqual(readiness["human_completion"]["character_designs"], {})
        self.assertIsNone(readiness["human_completion"]["visual_style_description"])


    def test_packet_allows_distinct_story_styles_without_global_style_lock(self):
        report = source_report()
        second = source_report()["items"][0]
        second["content_id"] = "second-story"
        second["story_context"]["content_id"] = "second-story"
        second["story_context"]["title"] = "A Different Story"
        report["items"].append(second)
        packet = build_packet(report)
        policy = packet["visual_direction_policy"]
        self.assertEqual(policy["scope"], "per_story")
        self.assertFalse(policy["global_style_lock"])
        self.assertTrue(policy["scene_composition_may_vary"])
        self.assertEqual(policy["character_and_prop_continuity_scope"], "within_story")
        self.assertTrue(policy["story_style_must_be_human_authored_or_confirmed"])
        self.assertTrue(policy["ai_visual_direction_is_proposal_only"])
        self.assertEqual(packet["task_count"], 2)

    def test_missing_scene_id_is_explicitly_not_archive_eligible(self):
        report = source_report()
        del report["items"][0]["missing_shots"][0]["scene_id"]
        task = build_packet(report)["tasks"][0]
        self.assertEqual(task["scene_identity_status"],
                         "missing_scene_id_not_archive_eligible")
        self.assertEqual(task["scene_id"], "")
        self.assertEqual(task["scene_identity_source"], "unresolved")
        self.assertFalse(task["archive_eligible"])

    def test_rejects_untrusted_or_publication_enabled_report(self):
        for change in (
            {"publication_approval": True},
            {"automatic_image_generation": True},
            {"automatic_scene_substitution": True},
            {"semantic_quality": "approved"},
            {"schema_version": 1},
        ):
            report = source_report()
            report.update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                build_packet(report)

    def test_exact_duplicate_diagnostic_is_collapsed(self):
        report = source_report()
        report["items"][0]["missing_shots"].append(
            dict(report["items"][0]["missing_shots"][0]))
        packet = build_packet(report)
        self.assertEqual(packet["task_count"], 1)
        self.assertEqual(len(packet["tasks"]), 1)

    def test_conflicting_duplicate_story_scene_identity_rejected(self):
        report = source_report()
        report["items"][0]["missing_shots"].append(
            dict(report["items"][0]["missing_shots"][0], shot=3))
        with self.assertRaisesRegex(ValueError, "duplicate_artwork_review_identity"):
            build_packet(report)

    def test_atomic_export_and_no_source_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            report = root / "gaps.json"
            output = root / "review" / "packet.json"
            report.write_text(json.dumps(source_report()), encoding="utf-8")
            result = write_packet(report, output)
            packet = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result["task_count"], 1)
            self.assertFalse(result["publication_approval"])
            self.assertFalse(packet["publication_triggered"])
            self.assertFalse(output.with_suffix(".json.tmp").exists())
            with self.assertRaisesRegex(ValueError, "must_not_overwrite"):
                write_packet(report, report)


if __name__ == "__main__":
    unittest.main()
