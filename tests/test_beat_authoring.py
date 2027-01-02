import unittest

from astra_v2.beat_authoring import authoring_brief, validate_authored_beats

SHORT = [{"duration": 2.1}] * 4


def good_beats(count=12):
    roles = (["hook", "setup", "complication"]
             + ["escalation"] * (count - 5)
             + ["turn", "cliffhanger_or_payoff"])
    return [{
        "duration": 4.5,
        "role": roles[i],
        "motion": "character_runs_across_frame",
        "narration": f"unique{i} story{i} moment{i} unfolds{i} now{i}",
    } for i in range(count)]


class AuthoringBriefTests(unittest.TestCase):
    def test_short_beats_brief_marks_added_slots_new_story(self):
        brief = authoring_brief(SHORT)
        self.assertTrue(brief["brief_ready"])
        self.assertFalse(brief["publisher_eligible"])
        self.assertEqual(brief["additional_beats_needed"], 8)
        self.assertEqual(len(brief["slots"]), 12)
        self.assertTrue(all(s["existing"] for s in brief["slots"][:4]))
        self.assertTrue(all(s["must_be_new_story"]
                            for s in brief["slots"][4:]))
        self.assertEqual(brief["slots"][0]["role"], "hook")
        self.assertIn("hook_within_first_2_seconds",
                      brief["slots"][0]["requirements"])
        self.assertEqual(brief["slots"][-1]["role"],
                         "cliffhanger_or_payoff")

    def test_invalid_beats_fail_closed(self):
        brief = authoring_brief([])
        self.assertFalse(brief["brief_ready"])
        self.assertIn("no_beats_recorded", brief["reasons"])

    def test_over_target_brief_refused(self):
        brief = authoring_brief([{"duration": 30.0}] * 3)
        self.assertFalse(brief["brief_ready"])


class ValidateAuthoredBeatsTests(unittest.TestCase):
    def test_good_beats_ready(self):
        result = validate_authored_beats(good_beats())
        self.assertTrue(result["ready_for_render_review"], result)
        self.assertFalse(result["publisher_eligible"])

    def test_current_production_shape_rejected(self):
        beats = [{"duration": 2.1, "narration": "a fox waits",
                  "motion": "slow_zoom"}] * 4
        result = validate_authored_beats(beats)
        self.assertFalse(result["ready_for_render_review"])
        self.assertIn("duration_under_target", result["reasons"])
        self.assertTrue(any("motion" in r for r in result["reasons"]))

    def test_near_duplicate_beats_rejected(self):
        beats = good_beats()
        beats[5]["narration"] = beats[4]["narration"]
        result = validate_authored_beats(beats)
        self.assertFalse(result["ready_for_render_review"])
        self.assertTrue(any("near_duplicate" in r
                            for r in result["reasons"]))

    def test_missing_narration_rejected(self):
        beats = good_beats()
        beats[0]["narration"] = ""
        result = validate_authored_beats(beats)
        self.assertIn("beat_0_narration_missing", result["reasons"])

    def test_role_out_of_order_rejected(self):
        beats = good_beats()
        beats[0]["role"] = "turn"
        result = validate_authored_beats(beats)
        self.assertIn("beat_0_role_out_of_order", result["reasons"])

    def test_empty_fails_closed(self):
        result = validate_authored_beats([])
        self.assertFalse(result["ready_for_render_review"])
        self.assertEqual(result["reasons"], ["no_beats_recorded"])


if __name__ == "__main__":
    unittest.main()
