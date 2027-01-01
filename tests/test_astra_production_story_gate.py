import unittest
from unittest.mock import patch
from astra_v2.autonomous_story_proposals import proposal
from astra_v2.production_story_gate import candidate_issues, approved_authored_candidates
from astra_v2.story_forge import catalog


class ProductionStoryGateTests(unittest.TestCase):
    def test_unreviewed_proposals_never_auto_approved(self):
        draft = proposal(0)
        self.assertIn("not_reviewed_authored_story", candidate_issues(draft))
        self.assertEqual(approved_authored_candidates([draft]), [])

    def test_autonomous_mode_removes_human_kind_gate_but_keeps_machine_gates(self):
        story = next(
            (dict(item, kind="unreviewed_causal_draft")
             for item in catalog(limit=256)
             if item.get("kind") == "authored_causal_story"
             and not candidate_issues(item)),
            None,
        )
        self.assertIsNotNone(story, "A structurally valid story fixture is required")
        with patch.dict("os.environ", {"ASTRA_AUTONOMOUS_PUBLISHING": "1"}):
            issues = candidate_issues(story)
            self.assertNotIn("not_reviewed_authored_story", issues)
            self.assertNotIn("publication_unreviewed_causal_draft", issues)
            self.assertIn(story, approved_authored_candidates([story]))
            story["production_ready"] = False
            self.assertEqual(approved_authored_candidates([story]), [])
            self.assertIn("not_production_ready", candidate_issues(story))

    def test_reviewed_forge_story_can_pass_without_bypassing_gates(self):
        stories = catalog(limit=256)
        approved = approved_authored_candidates(stories)
        self.assertTrue(all(s["kind"] == "authored_causal_story" and
                            s["production_ready"] is True for s in approved))
        self.assertTrue(all(not candidate_issues(s) for s in approved))

    def test_rocket_mechanical_repair_is_blocked_without_verified_scene_art(self):
        story = {
            "kind": "authored_causal_story",
            "production_ready": True,
            "plot_fingerprint": "rocket-repair-regression",
            "title": "The Copper Fin Rescue",
            "content_id": "copper-fin-regression",
            "story_beats": [{
                "speech": "The rabbit opened the rocket side hatch. A copper bolt had slipped from its bracket, leaving the steering fin loose.",
                "visual": "rocket",
                "visual_prompt": "rocket: The rabbit opened the rocket side hatch and repaired the copper bolt.",
            }],
        }
        issues = candidate_issues(story)
        self.assertTrue(any("unsupported_mechanical_rig_action_requires_scene_art" in issue
                            for issue in issues), issues)
        self.assertEqual(approved_authored_candidates([story]), [])

    def test_mismatched_signal_and_human_scenes_are_blocked_pre_render(self):
        base = {
            "kind": "authored_causal_story",
            "production_ready": True,
            "plot_fingerprint": "scene-contract-regression",
            "title": "A Story",
            "content_id": "scene-contract-regression",
        }
        cases = (
            ({"visual": "signal",
              "speech": "An owl watched storm clouds gather before dawn.",
              "visual_prompt": "An owl watches storm clouds gather beneath a darkening sky."},
             "signal_graphic_does_not_depict_narrated_event"),
            ({"visual": "forest",
              "speech": "The stationmaster carried the missing papers.",
              "visual_prompt": "forest: The stationmaster carries the papers."},
             "human_actor_not_supported_by_directed_icons"),
        )
        for beat, expected in cases:
            story = {**base, "story_beats": [beat, {"visual": "forest", "speech": "The rabbit waited beneath the old oak.", "visual_prompt": "forest: A rabbit waits beneath an oak."}]}
            with self.subTest(expected=expected):
                issues = candidate_issues(story)
                self.assertTrue(any(expected in issue for issue in issues), issues)
                self.assertEqual(approved_authored_candidates([story]), [])

    def test_scene_preflight_collects_all_issues_even_after_publication_rejection(self):
        story = {
            "kind": "authored_causal_story",
            "production_ready": True,
            "plot_fingerprint": "multi-scene-preflight-regression",
            "title": "A Story",
            "content_id": "multi-scene-preflight-regression",
            "story_beats": [
                {"visual": "signal", "speech": "An owl watched storm clouds gather.",
                 "visual_prompt": "An owl watches storm clouds gather beneath a darkening sky."},
                {"visual": "forest", "speech": "The stationmaster carried the papers.",
                 "visual_prompt": "forest: The stationmaster carries the papers."},
            ],
        }
        with patch("astra_v2.production_story_gate.publication_rejection",
                   return_value="forced_regression"):
            issues = candidate_issues(story)
        self.assertIn("publication_forced_regression", issues)
        self.assertTrue(any("scene_1_signal_graphic_does_not_depict_narrated_event" in issue
                            for issue in issues), issues)
        self.assertTrue(any("scene_2_human_actor_not_supported_by_directed_icons" in issue
                            for issue in issues), issues)

    def test_additional_human_roles_are_blocked_in_generic_scenes(self):
        base = {
            "kind": "authored_causal_story",
            "production_ready": True,
            "plot_fingerprint": "human-role-regression",
            "title": "A Story",
            "content_id": "human-role-regression",
        }
        for role in ("night clerk", "young historian", "inventor", "astronaut",
                     "pilot", "coach", "apprentice", "runner"):
            story = {**base, "story_beats": [
                {"visual": "forest",
                 "speech": f"The {role} carried the missing map through the forest.",
                 "visual_prompt": f"forest: The {role} carries a map."},
                {"visual": "forest", "speech": "The rabbit waited beneath the old oak.",
                 "visual_prompt": "forest: A rabbit waits beneath an oak."},
            ]}
            with self.subTest(role=role):
                self.assertTrue(any("human_actor_not_supported_by_directed_icons" in issue
                                    for issue in candidate_issues(story)), candidate_issues(story))

    def test_truthful_signal_scene_is_not_blanket_rejected(self):
        story = {
            "kind": "authored_causal_story",
            "production_ready": True,
            "plot_fingerprint": "valid-signal-regression",
            "title": "The Owl and the Radio",
            "content_id": "valid-signal-regression",
            "story_beats": [{
                "visual": "signal",
                "speech": "The owl heard the radio signal grow stronger as the storm cleared.",
                "visual_prompt": "signal: The owl hears a radio signal.",
            }],
        }
        self.assertFalse(any("signal_graphic_does_not_depict_narrated_event" in issue
                             for issue in candidate_issues(story)))

    def test_novelty_excludes_published_fingerprint(self):
        approved = approved_authored_candidates(catalog(limit=256))
        if not approved:
            self.skipTest("No authored story passes editorial checks")
        story = approved[0]
        self.assertIn("narrative_duplicate",
                      candidate_issues(story, [{"plot_fingerprint": story["plot_fingerprint"]}]))
        self.assertEqual(approved_authored_candidates([story],
                         [{"plot_fingerprint": story["plot_fingerprint"]}]), [])


if __name__ == "__main__":
    unittest.main()
