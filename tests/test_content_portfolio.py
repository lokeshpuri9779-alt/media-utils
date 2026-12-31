"""Tests for astra_v2.content_portfolio (stdlib unittest, no pytest needed).

Run: python3 -m unittest tests.test_content_portfolio
  or python3 tests/test_content_portfolio.py
"""

import copy
import json
import os
import subprocess
import sys
import unittest
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from astra_v2 import content_portfolio as cp  # noqa: E402


class TestPillarData(unittest.TestCase):
    def test_flagship_plus_ten_pillars(self):
        self.assertEqual(len(cp.PILLARS), 11)
        self.assertEqual(cp.PILLARS[0]["id"], "banyan_story")
        ids = [p["id"] for p in cp.PILLARS]
        self.assertEqual(len(ids), len(set(ids)))
        for expected in ("what_if", "sounds_fake_facts", "guess_quiz",
                         "ranking_countdown", "science_visualised",
                         "comedy_skits", "satisfying_process",
                         "geography_india_wonders", "psychology_tricks",
                         "optical_visual_puzzles"):
            self.assertIn(expected, ids)

    def test_retired_lanes_absent(self):
        ids = {p["id"] for p in cp.PILLARS}
        names = " ".join(p["name"].lower() for p in cp.PILLARS)
        for lane in ("money", "trending"):
            self.assertNotIn(lane, ids)
            self.assertNotIn(lane, names)
        self.assertEqual(set(cp.RETIRED_LANES), {"money", "trending"})

    def test_style_packs_are_known_variety_packs(self):
        for pillar in cp.PILLARS:
            self.assertTrue(pillar["style_packs"], pillar["id"])
            for style in pillar["style_packs"]:
                self.assertIn(style, cp.STYLE_PACKS)
            self.assertTrue(pillar["hook_types"], pillar["id"])
            lo = pillar["length_seconds"]["min"]
            hi = pillar["length_seconds"]["max"]
            self.assertLess(lo, hi)
            self.assertGreaterEqual(lo, 20)
            self.assertLessEqual(hi, 50)

    def test_factual_pillars_require_sources(self):
        factual = {p["id"] for p in cp.PILLARS if p["factual"]}
        self.assertEqual(factual, {
            "what_if", "sounds_fake_facts", "guess_quiz",
            "ranking_countdown", "science_visualised", "satisfying_process",
            "geography_india_wonders", "psychology_tricks"})
        for pillar in cp.PILLARS:
            self.assertEqual(pillar["source_required"], pillar["factual"],
                             pillar["id"])

    def test_caps_and_flagship_share(self):
        flagship = cp.PILLAR_BY_ID["banyan_story"]
        self.assertEqual((flagship["cap_per_week_7"],
                          flagship["cap_per_week_14"]), (3, 6))
        self.assertEqual(cp.flagship_target(7), 3)
        self.assertEqual(cp.flagship_target(14), 5)
        # Quiz stays capped (nine-lane decision).
        quiz = cp.PILLAR_BY_ID["guess_quiz"]
        self.assertEqual((quiz["cap_per_week_7"], quiz["cap_per_week_14"]),
                         (1, 2))
        for pillar in cp.PILLARS:
            self.assertGreaterEqual(pillar["cap_per_week_7"], 1)
            self.assertGreaterEqual(pillar["cap_per_week_14"],
                                    pillar["cap_per_week_7"])

    def test_opt_in_flag(self):
        self.assertFalse(cp.portfolio_enabled({}))
        self.assertFalse(cp.portfolio_enabled({"ASTRA_PORTFOLIO": "0"}))
        self.assertFalse(cp.portfolio_enabled({"ASTRA_PORTFOLIO": "yes"}))
        self.assertTrue(cp.portfolio_enabled({"ASTRA_PORTFOLIO": "1"}))


class TestPlanner(unittest.TestCase):
    def test_constraints_over_many_seeds_7(self):
        for seed in range(300):
            plan = cp.plan_week(seed=seed, uploads=7)
            self.assertEqual(cp.validate_week(plan), [], "seed %d" % seed)
            counts = Counter(s["pillar"] for s in plan)
            self.assertEqual(counts["banyan_story"], 3)
            # Non-flagship slots are all distinct pillars (variety).
            others = [s["pillar"] for s in plan
                      if s["pillar"] != "banyan_story"]
            self.assertEqual(len(others), len(set(others)))

    def test_constraints_over_many_seeds_14(self):
        for seed in range(200):
            plan = cp.plan_week(seed=seed, uploads=14)
            self.assertEqual(cp.validate_week(plan), [], "seed %d" % seed)
            counts = Counter(s["pillar"] for s in plan)
            self.assertEqual(counts["banyan_story"], 5)
            for pid, count in counts.items():
                self.assertLessEqual(count, cp.cap_for(pid, 14))

    def test_no_adjacent_same_or_quiz_family(self):
        for uploads in (7, 14):
            for seed in range(100):
                plan = cp.plan_week(seed=seed, uploads=uploads)
                for prev, cur in zip(plan, plan[1:]):
                    self.assertNotEqual(prev["pillar"], cur["pillar"])
                    self.assertFalse(
                        prev["pillar"] in cp.QUIZ_FAMILY
                        and cur["pillar"] in cp.QUIZ_FAMILY)

    def test_determinism(self):
        history = ["what_if", "banyan_story", "comedy_skits"]
        a = cp.plan_week(seed=42, history=history, uploads=7)
        b = cp.plan_week(seed=42, history=list(history), uploads=7)
        self.assertEqual(a, b)
        c = cp.plan_week(seed=43, history=history, uploads=7)
        self.assertNotEqual(a, c)

    def test_every_slot_safeguards(self):
        for seed in range(50):
            for slot in cp.plan_week(seed=seed, uploads=14):
                self.assertIs(slot["publisher_eligible"], False)
                pillar = cp.PILLAR_BY_ID[slot["pillar"]]
                self.assertEqual(slot["source_check_required"],
                                 pillar["source_required"])
                if pillar["factual"]:
                    self.assertIs(slot["source_required"], True)
                self.assertIn(slot["style_pack"], pillar["style_packs"])
                self.assertIn(slot["hook_type"], pillar["hook_types"])
                self.assertEqual(slot["identity_device"],
                                 pillar["identity_device"])

    def test_history_downweights_recent_pillars(self):
        # A pillar used in the last 3 slots should appear far less often
        # than its base rate when history is supplied.
        history = ["banyan_story", "what_if", "banyan_story", "what_if"]
        hits = sum(
            1 for seed in range(200)
            if any(s["pillar"] == "what_if"
                   for s in cp.plan_week(seed=seed, history=history)))
        base = sum(
            1 for seed in range(200)
            if any(s["pillar"] == "what_if"
                   for s in cp.plan_week(seed=seed)))
        self.assertLess(hits, base * 0.6)

    def test_history_style_and_hook_avoided_first_slot(self):
        history = [{
            "pillar": "comedy_skits",
            "style_pack": "flat_vector",
            "hook_type": "wish_statement",
        }]
        for seed in range(50):
            first = cp.plan_week(seed=seed, history=history)[0]
            pillar = cp.PILLAR_BY_ID[first["pillar"]]
            if len(pillar["style_packs"]) > 1:
                self.assertNotEqual(first["style_pack"], "flat_vector")
            if "wish_statement" in pillar["hook_types"]:
                self.assertNotEqual(first["hook_type"], "wish_statement")

    def test_rotation_covers_all_pillars_over_weeks(self):
        seen = set()
        history = []
        for week in range(6):
            plan = cp.plan_week(seed=1000 + week, history=history, uploads=7)
            seen.update(s["pillar"] for s in plan)
            history = (history + [s["pillar"] for s in plan])[-14:]
        self.assertEqual(seen, {p["id"] for p in cp.PILLARS})

    def test_invalid_uploads_rejected(self):
        with self.assertRaises(ValueError):
            cp.plan_week(seed=1, uploads=0)


class TestValidatorRejects(unittest.TestCase):
    def setUp(self):
        self.plan = cp.plan_week(seed=7, uploads=7)

    def test_valid_plan_passes(self):
        self.assertEqual(cp.validate_week(self.plan), [])

    def test_empty_and_garbage_plans(self):
        self.assertTrue(cp.validate_week([]))
        self.assertTrue(cp.validate_week(None))
        self.assertTrue(cp.validate_week(["banyan_story"]))

    def test_adjacent_same_pillar(self):
        plan = copy.deepcopy(self.plan)
        plan[1]["pillar"] = plan[0]["pillar"]
        # Keep other fields consistent so adjacency is the failure.
        pillar = cp.PILLAR_BY_ID[plan[1]["pillar"]]
        plan[1].update(style_pack=pillar["style_packs"][0],
                       hook_type=pillar["hook_types"][0],
                       identity_device=pillar["identity_device"],
                       factual=pillar["factual"],
                       source_required=pillar["source_required"],
                       source_check_required=pillar["source_required"],
                       target_seconds=pillar["length_seconds"]["min"])
        errors = cp.validate_week(plan)
        self.assertTrue(any("adjacent" in e for e in errors), errors)

    def test_quiz_family_consecutive(self):
        plan = []
        for pid in ("guess_quiz", "optical_visual_puzzles", "banyan_story",
                    "what_if", "banyan_story", "comedy_skits",
                    "banyan_story"):
            pillar = cp.PILLAR_BY_ID[pid]
            plan.append({
                "pillar": pid, "style_pack": pillar["style_packs"][0],
                "hook_type": pillar["hook_types"][0],
                "target_seconds": pillar["length_seconds"]["min"],
                "factual": pillar["factual"],
                "source_required": pillar["source_required"],
                "source_check_required": pillar["source_required"],
                "identity_device": pillar["identity_device"],
                "publisher_eligible": False,
            })
        errors = cp.validate_week(plan)
        self.assertTrue(any("quiz-family" in e for e in errors), errors)

    def test_cap_exceeded_and_flagship_share(self):
        plan = copy.deepcopy(cp.plan_week(seed=3, uploads=14))
        # Turn two non-flagship slots into extra flagship episodes: 7 > cap 6
        # and flagship share wrong.
        turned = 0
        flagship = cp.PILLAR_BY_ID["banyan_story"]
        for slot in plan:
            if slot["pillar"] != "banyan_story" and turned < 2:
                slot.update(pillar="banyan_story",
                            style_pack=flagship["style_packs"][0],
                            hook_type=flagship["hook_types"][0],
                            identity_device=flagship["identity_device"],
                            factual=False, source_required=False,
                            source_check_required=False, target_seconds=40)
                turned += 1
        errors = cp.validate_week(plan)
        self.assertTrue(any("cap" in e for e in errors), errors)
        self.assertTrue(any("flagship" in e for e in errors), errors)

    def test_retired_lane_rejected(self):
        for lane in ("money", "trending"):
            plan = copy.deepcopy(self.plan)
            plan[1]["pillar"] = lane
            errors = cp.validate_week(plan)
            self.assertTrue(any("retired" in e for e in errors), errors)

    def test_factual_without_source_flag_rejected(self):
        plan = None
        for seed in range(100):
            candidate = cp.plan_week(seed=seed, uploads=7)
            if any(s["factual"] for s in candidate):
                plan = candidate
                break
        self.assertIsNotNone(plan)
        for slot in plan:
            if slot["factual"]:
                slot["source_check_required"] = False
        errors = cp.validate_week(plan)
        self.assertTrue(any("source_check_required" in e for e in errors),
                        errors)

    def test_publisher_eligible_true_rejected(self):
        plan = copy.deepcopy(self.plan)
        plan[0]["publisher_eligible"] = True
        errors = cp.validate_week(plan)
        self.assertTrue(any("publisher_eligible" in e for e in errors),
                        errors)

    def test_bad_style_hook_length_identity_unknown(self):
        plan = copy.deepcopy(self.plan)
        plan[0]["style_pack"] = "neon_night" \
            if "neon_night" not in cp.PILLAR_BY_ID[
                plan[0]["pillar"]]["style_packs"] else "watercolour"
        plan[0]["hook_type"] = "not_a_hook"
        plan[0]["target_seconds"] = 999
        plan[0]["identity_device"] = "none"
        errors = cp.validate_week(plan)
        for needle in ("style_pack", "hook_type", "target_seconds",
                       "identity_device"):
            self.assertTrue(any(needle in e for e in errors), errors)
        plan = copy.deepcopy(self.plan)
        plan[0]["pillar"] = "horror_stories"
        self.assertTrue(any("unknown pillar" in e
                            for e in cp.validate_week(plan)))


class TestCli(unittest.TestCase):
    def run_cli(self, *args, env_extra=None, stdin=""):
        env = dict(os.environ)
        env.pop("ASTRA_PORTFOLIO", None)
        if env_extra:
            env.update(env_extra)
        root = os.path.join(os.path.dirname(__file__), "..")
        return subprocess.run(
            [sys.executable, "-m", "astra_v2.content_portfolio", *args],
            capture_output=True, text=True, cwd=root, env=env, timeout=30,
            input=stdin)

    def test_pillars_json(self):
        result = self.run_cli("pillars")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(len(data["pillars"]), 11)
        self.assertEqual(data["retired_lanes"], ["money", "trending"])

    def test_plan_requires_opt_in(self):
        result = self.run_cli("plan", "--seed", "1")
        self.assertEqual(result.returncode, 2)
        self.assertIn("ASTRA_PORTFOLIO=1", result.stderr)

    def test_plan_and_validate_round_trip(self):
        result = self.run_cli("plan", "--seed", "20270101", "--uploads", "7",
                              env_extra={"ASTRA_PORTFOLIO": "1"})
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["errors"], [])
        self.assertEqual(len(data["plan"]), 7)
        validate = self.run_cli("validate", "-", stdin=result.stdout)
        self.assertEqual(validate.returncode, 0, validate.stderr)
        self.assertTrue(json.loads(validate.stdout)["valid"])
        bad = json.loads(result.stdout)
        bad["plan"][0]["publisher_eligible"] = True
        validate = self.run_cli("validate", "-", stdin=json.dumps(bad))
        self.assertEqual(validate.returncode, 1)
        self.assertFalse(json.loads(validate.stdout)["valid"])


if __name__ == "__main__":
    unittest.main()
