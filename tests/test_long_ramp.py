import os
import unittest
from unittest.mock import patch

from astra_v2.long_ramp import (
    RAMP_STAGES, TARGET_LONG_PER_DAY, evaluate_long_stage, feasibility,
    plan_long_day, slot_times_ist, spacing_minutes, stage_cap,
)

GREEN = {"policy_signals": 0, "quota_rejections": 0,
         "originality_fail_rate": 0.0, "planned_long": 6,
         "confirmed_long_receipts": 6, "eligible_long_supply": 20}


class LongRampTests(unittest.TestCase):
    def test_stages_reach_twelve(self):
        self.assertEqual([c for c, _ in RAMP_STAGES], [2, 4, 6, 8, 10, 12])
        self.assertEqual(TARGET_LONG_PER_DAY, 12)
        self.assertEqual(stage_cap(5), 12)
        with self.assertRaises(ValueError):
            stage_cap(6)

    def test_safe_defaults_plan_zero(self):
        plan = plan_long_day(stage_index=5)
        self.assertEqual(plan["long_cap_per_day"], 0)
        self.assertFalse(plan["publisher_eligible"])
        self.assertTrue(plan["blockers"])

    def test_legacy_quota_caps_total_at_six(self):
        with patch.dict(os.environ, {"ASTRA_LONG_RAMP": "1"}):
            plan = plan_long_day(stage_index=5, eligible_long_supply=20,
                                 sourced_topics=20, trend_fresh=True,
                                 shorts_planned=2,
                                 quota_remaining_uploads=100)
        self.assertEqual(plan["long_cap_per_day"], 4)  # 6 total - 2 Shorts
        self.assertTrue(any(b.startswith("quota:") for b in plan["blockers"]))

    def test_unverified_bucket_fails_closed(self):
        plan = plan_long_day(stage_index=5, eligible_long_supply=20,
                             sourced_topics=20, trend_fresh=True,
                             quota_remaining_uploads=100,
                             quota_model="uploads_bucket")
        self.assertEqual(plan["long_cap_per_day"], 6)
        self.assertTrue(any("unverified" in b for b in plan["blockers"]))

    def test_verified_bucket_allows_twelve_when_supply_does(self):
        with patch.dict(os.environ, {"ASTRA_LONG_RAMP": "1"}):
            plan = plan_long_day(stage_index=5, eligible_long_supply=15,
                                 sourced_topics=15, trend_fresh=True,
                                 shorts_planned=9,
                                 quota_remaining_uploads=100,
                                 quota_model="uploads_bucket",
                                 quota_model_verified=True)
        self.assertEqual(plan["long_cap_per_day"], 12)
        self.assertEqual(plan["manifest_long_cap"], 12)
        self.assertEqual(len(plan["slots_ist"]), 12)
        self.assertFalse(plan["publisher_eligible"])

    def test_supply_and_sourcing_each_cap(self):
        base = dict(stage_index=2, trend_fresh=True,
                    quota_remaining_uploads=100,
                    quota_model="uploads_bucket", quota_model_verified=True)
        self.assertEqual(plan_long_day(eligible_long_supply=3,
                                       sourced_topics=9, **base)
                         ["long_cap_per_day"], 3)
        self.assertEqual(plan_long_day(eligible_long_supply=9,
                                       sourced_topics=2, **base)
                         ["long_cap_per_day"], 2)
        stale = plan_long_day(eligible_long_supply=9, sourced_topics=9,
                              **{**base, "trend_fresh": False})
        self.assertEqual(stale["long_cap_per_day"], 0)

    def test_slots_and_spacing(self):
        slots = slot_times_ist(12)
        self.assertEqual(slots[0], "07:00")
        self.assertEqual(slots[-1], "22:30")
        self.assertEqual(spacing_minutes(12), 84)
        self.assertEqual(spacing_minutes(2), 720)  # today's 12h guard
        self.assertEqual(slot_times_ist(0), [])

    def test_advance_only_on_green_evidence(self):
        d = evaluate_long_stage(stage_index=0, days_at_stage=3, metrics=GREEN)
        self.assertEqual((d["action"], d["next_long_cap_per_day"]),
                         ("advance", 4))
        d = evaluate_long_stage(stage_index=0, days_at_stage=1, metrics=GREEN)
        self.assertEqual(d["action"], "hold")

    def test_policy_stops_quota_and_originality_roll_back(self):
        for key, val, action in [("policy_signals", 1, "stop"),
                                 ("quota_rejections", 1, "rollback"),
                                 ("originality_fail_rate", 0.5, "rollback")]:
            d = evaluate_long_stage(stage_index=2, days_at_stage=9,
                                    metrics={**GREEN, key: val})
            self.assertEqual(d["action"], action, key)

    def test_receipt_shortfall_and_thin_supply_hold(self):
        d = evaluate_long_stage(
            stage_index=1, days_at_stage=9,
            metrics={**GREEN, "confirmed_long_receipts": 2})
        self.assertEqual(d["action"], "hold")
        d = evaluate_long_stage(
            stage_index=1, days_at_stage=9,
            metrics={**GREEN, "eligible_long_supply": 3})
        self.assertEqual(d["action"], "hold")

    def test_target_stage_holds_and_measures(self):
        d = evaluate_long_stage(stage_index=5, days_at_stage=30,
                                metrics=GREEN)
        self.assertEqual(d["action"], "hold")
        self.assertEqual(d["next_long_cap_per_day"], 12)

    def test_feasibility_names_the_real_blockers(self):
        f = feasibility()
        self.assertEqual(f["stages"], [2, 4, 6, 8, 10, 12])
        joined = " ".join(f["blockers"])
        for needle in ("supply", "sourcing", "quota", "cadence"):
            self.assertIn(needle, joined)
        self.assertFalse(f["publisher_eligible"])


if __name__ == "__main__":
    unittest.main()
