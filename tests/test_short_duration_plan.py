import unittest

from astra_v2.short_duration_plan import plan_short_duration


class ShortDurationPlanTests(unittest.TestCase):
    def test_production_four_beat_short_needs_added_beats(self):
        # The recurring 2027-01-02 shape: 4 beats x 2.1s = 8.4s.
        plan = plan_short_duration([{"duration": 2.1}] * 4)
        self.assertTrue(plan["report_only"])
        self.assertFalse(plan["publisher_eligible"])
        self.assertTrue(plan["plan_ready"])
        self.assertEqual(plan["verdict"], "under_target")
        self.assertEqual(plan["beat_seconds"], 8.4)
        # Honest stretch cap: 4 x min(2.1*1.5, 6.0) = 12.6s, not 45s.
        self.assertEqual(plan["honest_max_seconds"], 12.6)
        self.assertFalse(plan["stretch_alone_reaches_band"])
        self.assertGreater(plan["additional_beats_needed"], 0)
        self.assertTrue(plan["planned_within_band"])
        self.assertEqual(plan["role_slots"][0], "hook")
        self.assertEqual(plan["role_slots"][-1], "cliffhanger_or_payoff")
        self.assertEqual(len(plan["role_slots"]), plan["planned_beats"])

    def test_padding_is_never_the_plan(self):
        plan = plan_short_duration([2.1, 2.1, 2.1, 2.1])
        self.assertTrue(plan["padding_rejected"])
        self.assertIn("real_motion_not_near_static",
                      plan["added_beat_requirements"])

    def test_in_band_needs_no_added_beats(self):
        plan = plan_short_duration([{"duration": 5.0}] * 10)
        self.assertEqual(plan["verdict"], "in_band")
        self.assertEqual(plan["additional_beats_needed"], 0)
        self.assertEqual(plan["beat_seconds"], 50.0)

    def test_over_target_asks_for_trim(self):
        plan = plan_short_duration([6.0] * 12)
        self.assertEqual(plan["verdict"], "over_target")
        self.assertEqual(plan["trim_seconds"], 12.0)
        self.assertEqual(plan["additional_beats_needed"], 0)

    def test_stretch_alone_can_close_a_small_gap(self):
        # 9 x 4.8s = 43.2s; honest stretch to 9 x 6.0 cap reaches band.
        plan = plan_short_duration([4.8] * 9)
        self.assertEqual(plan["verdict"], "under_target")
        self.assertTrue(plan["stretch_alone_reaches_band"])
        self.assertEqual(plan["additional_beats_needed"], 0)

    def test_word_budget_matches_band(self):
        plan = plan_short_duration([2.1] * 4)
        self.assertEqual(plan["narration_word_budget"], [112, 150])

    def test_invalid_beats_fail_closed(self):
        for beats in (None, [], [{"duration": "x"}], [0], [-1.0],
                      [{"duration": True}], [float("nan")]):
            plan = plan_short_duration(beats)
            self.assertFalse(plan["plan_ready"], beats)
            self.assertEqual(plan["verdict"], "invalid")
            self.assertFalse(plan["publisher_eligible"])
            self.assertTrue(plan["reasons"])

    def test_input_not_mutated(self):
        beats = [{"duration": 2.1} for _ in range(4)]
        plan_short_duration(beats)
        self.assertEqual(beats, [{"duration": 2.1}] * 4)


if __name__ == "__main__":
    unittest.main()
