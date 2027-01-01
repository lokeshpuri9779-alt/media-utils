import copy
import tempfile
import unittest
from pathlib import Path

from astra_v2.series_lane import (
    catalog, hook_variants, lane_enabled, load_state, mark_episode, new_state,
    next_episode, plan_series, save_state, score_hook, select_for_autonomy,
    validate_retention, validate_series,
)

PREMISE = {"title": "The Door That Remembered the Moon",
           "protagonist": "Niko", "episodes": 6, "object": "the silver bell"}


class PlanSeriesTests(unittest.TestCase):
    def test_plan_shape_and_continuity(self):
        plan = plan_series(PREMISE)
        self.assertEqual(len(plan["episodes"]), 6)
        self.assertTrue(plan["originality"]["passed"])
        self.assertFalse(plan["publisher_eligible"])
        for i, ep in enumerate(plan["episodes"], start=1):
            self.assertEqual(ep["series_episode"], i)
            self.assertIn(f"Ep {i}", ep["title"])
            self.assertIn("playlist", ep["description"].casefold()
                          + ep["playlist_cue"].casefold())
            self.assertFalse(ep["production_ready"])  # gates decide, not us
            roles = [b["story_beat"] for b in ep["story_beats"]]
            self.assertEqual(roles[0], "hook")
            self.assertEqual(roles[-1], "tease")
            if i < 6:
                self.assertIn("cliffhanger", roles)
            else:
                self.assertIn("payoff", roles)
                self.assertTrue(ep["series_finale"])
            if i > 1:
                self.assertTrue(ep["continuity"]["previous_cliffhanger"])
                self.assertIn("last time",
                              ep["story_beats"][0]["speech"].casefold())

    def test_deterministic_and_seed_variation(self):
        a, b = plan_series(PREMISE), plan_series(PREMISE)
        self.assertEqual(a, b)
        c = plan_series({**PREMISE, "seed": "another-seed"})
        self.assertNotEqual([e["hook"] for e in a["episodes"]],
                            [e["hook"] for e in c["episodes"]])

    def test_episode_count_bounds(self):
        for bad in (4, 8, "6", True):
            with self.assertRaises(ValueError):
                plan_series({**PREMISE, "episodes": bad})
        for good in (5, 7):
            self.assertEqual(
                len(plan_series({**PREMISE, "episodes": good})["episodes"]),
                good)

    def test_missing_premise_fields_fail_closed(self):
        with self.assertRaises(ValueError):
            plan_series({"title": "X"})
        with self.assertRaises(TypeError):
            plan_series("nope")

    def test_variety_across_seeds(self):
        for seed in range(10):
            plan = plan_series({**PREMISE, "seed": str(seed),
                                "episodes": 5 + seed % 3})
            hooks = [e["hook"] for e in plan["episodes"]]
            self.assertEqual(len(set(hooks)), len(hooks))
            settings = [e["continuity"]["setting"] for e in plan["episodes"]]
            self.assertTrue(all(x != y for x, y in zip(settings, settings[1:])))


class HookTests(unittest.TestCase):
    def test_variants_are_seeded_and_scored(self):
        facts = {"protagonist": "Niko", "setting": "the clock tower",
                 "object": "the silver bell", "seed": "s1"}
        variants = hook_variants(facts, count=3)
        self.assertEqual(variants, hook_variants(facts, count=3))
        self.assertEqual(len({v["hook_type"] for v in variants}), 3)
        for variant in variants:
            self.assertTrue(score_hook(
                {**variant, "caption_present": True})["passed"], variant)

    def test_intro_preamble_is_hard_fail(self):
        verdict = score_hook({
            "on_screen_text": "WELCOME BACK",
            "speech": "Welcome to the channel, subscribe for part two!",
            "caption_present": True})
        self.assertFalse(verdict["passed"])
        self.assertIn("intro_or_subscribe_preamble_in_hook",
                      verdict["hard_failures"])
        self.assertFalse(verdict["publisher_eligible"])

    def test_missing_hook_text_is_hard_fail(self):
        verdict = score_hook({"speech": "Something happened."})
        self.assertFalse(verdict["passed"])
        self.assertIn("missing_on_screen_hook_text", verdict["hard_failures"])


class RetentionTests(unittest.TestCase):
    def test_planned_episodes_pass(self):
        for ep in plan_series(PREMISE)["episodes"]:
            verdict = validate_retention(ep)
            self.assertTrue(verdict["passed"], verdict)
            self.assertGreaterEqual(verdict["total_seconds"], 45.0)
            self.assertLessEqual(verdict["total_seconds"], 60.0)

    def test_long_hook_and_no_cliffhanger_fail(self):
        ep = copy.deepcopy(plan_series(PREMISE)["episodes"][0])
        ep["story_beats"][0]["duration"] = 12.0
        for beat in ep["story_beats"]:
            if beat["story_beat"] == "cliffhanger":
                beat["story_beat"] = "build"
        verdict = validate_retention(ep)
        self.assertFalse(verdict["passed"])
        self.assertIn("hook_beat_longer_than_four_seconds", verdict["issues"])
        self.assertIn("series_episode_without_cliffhanger", verdict["issues"])


class OriginalityTests(unittest.TestCase):
    def test_duplicate_episode_script_rejected(self):
        plan = plan_series(PREMISE)
        plan["episodes"][1]["story_beats"] = copy.deepcopy(
            plan["episodes"][0]["story_beats"])
        plan["episodes"][1]["hook"] = plan["episodes"][0]["hook"]
        verdict = validate_series(plan)
        self.assertFalse(verdict["passed"])
        self.assertIn("repeated_episode_hooks", verdict["issues"])


class StateAndAutonomyTests(unittest.TestCase):
    def setUp(self):
        self.plan = plan_series(PREMISE)
        self.state = new_state(self.plan)

    def test_episodes_progress_strictly_in_order(self):
        self.assertEqual(next_episode(self.plan, self.state)["series_episode"], 1)
        with self.assertRaises(ValueError):
            mark_episode(self.state, 2, "queued")
        mark_episode(self.state, 1, "queued")
        with self.assertRaises(ValueError):  # no receipt, no published claim
            mark_episode(self.state, 1, "published")
        mark_episode(self.state, 1, "published", receipt_id="yt-video-123")
        self.assertEqual(next_episode(self.plan, self.state)["series_episode"], 2)

    def test_state_round_trip_and_corrupt_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "series_state.json"
            save_state(path, self.state)
            self.assertEqual(load_state(path), self.state)
            path.write_text("{corrupt", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                load_state(path)
            self.assertEqual(load_state(Path(tmp) / "missing.json"), {})

    def test_autonomy_seam_respects_lane_quota_and_approval(self):
        self.assertIsNone(select_for_autonomy(
            self.plan, self.state, enabled=False, quota_remaining=5))
        self.assertIsNone(select_for_autonomy(
            self.plan, self.state, enabled=True, quota_remaining=0))
        picked = select_for_autonomy(
            self.plan, self.state, enabled=True, quota_remaining=2,
            approval_required=True)
        self.assertEqual(picked["candidate"]["series_episode"], 1)
        self.assertTrue(picked["approval_required"])
        self.assertFalse(picked["publisher_eligible"])
        self.assertIn("publication_approval", picked["gates"])

    def test_catalog_empty_when_lane_off(self):
        self.assertEqual(catalog([PREMISE], enabled=False), [])
        episodes = catalog([PREMISE], enabled=True)
        self.assertEqual(len(episodes), 6)
        self.assertTrue(all(e["story_beats"] for e in episodes))

    def test_lane_default_off(self):
        self.assertFalse(lane_enabled(False))
        self.assertTrue(lane_enabled(True))


if __name__ == "__main__":
    unittest.main()
