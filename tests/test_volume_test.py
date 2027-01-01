import os
import unittest
from unittest.mock import patch

from astra_v2.volume_test import (
    RAMP_STAGES, enabled, evaluate_day, feasibility, plan_day, stage_cap,
)

GREEN = {"viewed_vs_swiped": 0.7, "avg_view_pct": 0.6,
         "originality_fail_rate": 0.0, "monotony_fail_days": 0,
         "duplicate_rate": 0.0, "quota_rejections": 0,
         "policy_signals": 0, "supply_buffer": 100}


class FeasibilityTests(unittest.TestCase):
    def test_legacy_quota_blocks_66(self):
        f = feasibility(quota_model="legacy_shared", eligible_supply=500,
                        authored_per_day=100)
        self.assertEqual(f["quota_cap_per_day"], 6)
        self.assertFalse(f["feasible"])
        self.assertTrue(any("quota" in b for b in f["blockers"]))

    def test_uploads_bucket_fits_quota_but_supply_blocks(self):
        f = feasibility(eligible_supply=25, authored_per_day=0)
        self.assertEqual(f["quota_cap_per_day"], 100)
        self.assertFalse(f["feasible"])  # supply inflow 9/day, buffer <30
        self.assertEqual(f["spacing_hours_minimum"], 5.5)

    def test_feasible_only_with_supply_and_bucket(self):
        f = feasibility(eligible_supply=200, authored_per_day=60)
        self.assertTrue(f["feasible"], f["blockers"])
        self.assertFalse(f["publisher_eligible"])


class RampTests(unittest.TestCase):
    def test_stages_end_at_66(self):
        self.assertEqual(RAMP_STAGES[-1][0], 66)
        self.assertEqual(stage_cap(0), 2)

    def test_advance_when_green_and_min_days_met(self):
        d = evaluate_day(stage_index=0, days_at_stage=3, metrics=GREEN)
        self.assertEqual(d["action"], "advance")
        self.assertEqual(d["next_cap_per_day"], 4)

    def test_missing_analytics_holds(self):
        m = dict(GREEN, viewed_vs_swiped=None, avg_view_pct=None)
        d = evaluate_day(stage_index=2, days_at_stage=99, metrics=m)
        self.assertEqual(d["action"], "hold")

    def test_policy_signal_stops(self):
        d = evaluate_day(stage_index=3, days_at_stage=99,
                         metrics=dict(GREEN, policy_signals=1))
        self.assertEqual(d["action"], "stop")

    def test_quota_rejection_and_low_vvs_roll_back(self):
        self.assertEqual(evaluate_day(
            stage_index=3, days_at_stage=99,
            metrics=dict(GREEN, quota_rejections=1))["action"], "rollback")
        self.assertEqual(evaluate_day(
            stage_index=3, days_at_stage=99,
            metrics=dict(GREEN, viewed_vs_swiped=0.4))["action"], "rollback")

    def test_min_days_enforced(self):
        d = evaluate_day(stage_index=0, days_at_stage=1, metrics=GREEN)
        self.assertEqual(d["action"], "hold")


class PlanDayTests(unittest.TestCase):
    def test_cap_is_min_of_stage_supply_quota(self):
        with patch.dict(os.environ, {"ASTRA_VOLUME_TEST": "1"}):
            self.assertTrue(enabled())
            p = plan_day(stage_index=6, eligible_supply=10, quota_remaining=100)
            self.assertEqual(p["cap_per_day"], 10)
            self.assertFalse(p["publisher_eligible"])

    def test_monotony_fail_zeroes_cap(self):
        plans = [{"style": "flat_vector", "format": "mystery",
                  "hook_type": "statement", "ending": "twist",
                  "camera_moves": ["push_in"]} for _ in range(8)]
        p = plan_day(stage_index=3, eligible_supply=100,
                     quota_remaining=100, variety_plans=plans)
        self.assertEqual(p["cap_per_day"], 0)

    def test_disabled_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(enabled())


if __name__ == "__main__":
    unittest.main()
