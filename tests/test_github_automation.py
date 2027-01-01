import pathlib
import unittest

from astra_v2.github_automation import (
    analytics_summary, banyan_package_plan, ci_gate, day_plan,
    longform_plan, review_manifest, schedule_table, supply_decision)

ROOT = pathlib.Path(__file__).resolve().parents[1]
NEW_WORKFLOWS = (
    "astra-banyan-episode-render.yml",
    "astra-portfolio-nine-lane-plan.yml",
    "astra-longform-compile-plan.yml",
    "astra-analytics-feedback.yml",
    "astra-supply-replenishment.yml",
)


class GithubAutomationTests(unittest.TestCase):
    def test_schedule_covers_new_lanes(self):
        names = {row["workflow"] for row in schedule_table()}
        for name in ("astra-banyan-episode-render",
                     "astra-portfolio-nine-lane-plan",
                     "astra-longform-compile-plan",
                     "astra-analytics-feedback",
                     "astra-supply-replenishment",
                     "astra-parallel-caption-batch",
                     "astra-v2-longform"):
            self.assertIn(name, names)

    def test_review_manifest_fail_closed(self):
        m = review_manifest("x", "t", ["a.mp4"])
        self.assertFalse(m["publisher_eligible"])
        self.assertFalse(m["approved"])
        self.assertIn("signed_authorisation", m["gates_pending"])
        with self.assertRaises(ValueError):
            review_manifest("x", "t", [], gates={"bogus": True})

    def test_banyan_package_plan(self):
        plan = banyan_package_plan(0)
        self.assertFalse(plan["publisher_eligible"])
        self.assertTrue(plan["gates"]["packaging_qa"])
        self.assertEqual(len(plan["thumbnail_variants"]), 3)
        self.assertIn("kokoro", plan["voice"])

    def test_day_plan_no_retired_lanes(self):
        plan = day_plan("2027-01-01")
        self.assertTrue(plan["ok"])
        self.assertEqual(len(plan["nine_lane_day"]), 9)
        self.assertFalse(plan["publisher_eligible"])

    def test_supply_decision_thresholds(self):
        self.assertEqual(supply_decision(1)["action"], "author_batch_now")
        self.assertEqual(supply_decision(10)["action"], "author_batch")
        self.assertEqual(supply_decision(20)["action"], "top_up_when_idle")
        self.assertEqual(supply_decision(40)["action"], "none")

    def test_analytics_pace_only_when_verified(self):
        blind = analytics_summary({"analytics_state": {"status": "error"}})
        self.assertIsNone(blind["ypp_pace"])
        seen = analytics_summary({"subscribers": 500,
                                  "shorts_views_90d": 900_000})
        self.assertEqual(seen["ypp_pace"]["subs_needed"], 500)
        self.assertEqual(seen["ypp_pace"]["views_needed_jan_bar"], 9_100_000)

    def test_longform_plan_review_only(self):
        plan = longform_plan()
        self.assertFalse(plan["publisher_eligible"])
        self.assertIn("plan", plan)

    def test_ci_gate_never_auto_merges(self):
        green = ci_gate([{"name": "a", "status": "completed",
                          "conclusion": "success"}])
        self.assertTrue(green["merge_ready"])
        self.assertFalse(green["auto_merge"])
        red = ci_gate([{"name": "a", "status": "completed",
                        "conclusion": "failure"}])
        self.assertFalse(red["merge_ready"])
        self.assertFalse(ci_gate([])["merge_ready"])

    def test_workflows_contract(self):
        for name in NEW_WORKFLOWS:
            text = (ROOT / ".github/workflows" / name).read_text()
            self.assertIn("workflow_dispatch", text, name)
            self.assertIn("schedule:", text, name)
            self.assertIn("concurrency:", text, name)
            self.assertIn("timeout-minutes:", text, name)
            self.assertIn("cache: pip", text, name)
            self.assertIn("permissions:\n  contents: read", text, name)
            self.assertNotIn("contents: write", text, name)
            # No publishing bypass in automation workflows.
            self.assertNotIn("youtube", text.lower().replace(
                "no youtube upload", ""), name)


if __name__ == "__main__":
    unittest.main()
