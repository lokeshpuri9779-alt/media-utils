import unittest

from astra_v2.nine_lane_planner import (
    LANE_PROFILES, NINE_LANES, hook_pattern, plan_rotation,
    score_candidate, supply_feed,
)

def cand(lane, title, premise, **kw):
    return {"lane": lane, "title": title, "premise": premise,
            "approved": False, "production_ready": False,
            "published": False, **kw}

class TestNineLanePlanner(unittest.TestCase):
    def test_profiles_cover_nine_lanes(self):
        self.assertEqual(set(LANE_PROFILES), set(NINE_LANES))
        self.assertGreater(LANE_PROFILES["what_if"].weight,
                           LANE_PROFILES["brain_puzzle"].weight)

    def test_rotation_anti_repeat_and_caps(self):
        plan = plan_rotation(18, seed="t")
        lanes = [p["lane"] for p in plan if p["lane"]]
        for i in range(len(lanes) - 2):
            self.assertEqual(len(set(lanes[i:i + 3])), 3)
        for lane in NINE_LANES:
            self.assertLessEqual(lanes.count(lane),
                                 LANE_PROFILES[lane].daily_cap)
        # evidence lanes lead the plan
        self.assertIn(plan[0]["lane"],
                      {"what_if", "mystery", "science_explained"})
        self.assertTrue(all(p["publisher_eligible"] is False for p in plan))

    def test_rotation_deterministic(self):
        self.assertEqual(plan_rotation(9, seed="x"), plan_rotation(9, seed="x"))

    def test_quiz_lanes_never_consecutive(self):
        plan = plan_rotation(18, seed="q")
        for a, b in zip(plan, plan[1:]):
            if a["lane"] and b["lane"]:
                self.assertFalse(
                    LANE_PROFILES[a["lane"]].quiz_template
                    and LANE_PROFILES[b["lane"]].quiz_template)

    def test_score_penalises_similarity_and_unsourced_facts(self):
        history = [{"title": "The silent vanishing village",
                    "premise": "A silent village vanishes overnight mysteriously"}]
        samey = score_candidate(cand(
            "india_gk", "The silent vanishing village mystery",
            "A silent village vanishes overnight mysteriously"), history)
        fresh = score_candidate(cand(
            "what_if", "Earth stops spinning at noon",
            "Oceans surge toward the poles as rotation halts"), history)
        self.assertLess(samey["score"], fresh["score"])
        self.assertTrue(samey["factual_verification_required"])
        self.assertFalse(fresh["publisher_eligible"])

    def test_score_rejects_unknown_lane(self):
        with self.assertRaises(ValueError):
            score_candidate(cand("astrology", "T", "P"))

    def test_hook_pattern(self):
        self.assertEqual(hook_pattern("What if oceans vanished"), "question_open")
        self.assertEqual(hook_pattern("Imagine a silent city"), "imagine_open")

    def test_supply_feed_gates_and_interleaves(self):
        feed = supply_feed([
            cand("what_if", "Earth stops spinning",
                 "Oceans surge poleward in hours"),
            cand("what_if", "Gravity halves tomorrow",
                 "Jumping clears rooftops, oceans bulge"),
            cand("mystery", "The 3:17 train",
                 "A driverless train lists your name"),
            {"lane": "mystery", "title": "Bad flags", "premise": "x",
             "approved": True, "production_ready": False, "published": False},
            cand("what_if", "Earth stops spinning", "duplicate title row"),
        ])
        self.assertFalse(feed["publisher_eligible"])
        self.assertTrue(feed["review_required"])
        self.assertEqual(len(feed["rejected"]), 2)
        lanes = [e["lane"] for e in feed["admitted"]]
        self.assertNotEqual(lanes[0], lanes[1])

if __name__ == "__main__":
    unittest.main()
