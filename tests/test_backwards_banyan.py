import copy
import os
import unittest
from unittest import mock

from astra_v2 import backwards_banyan as bb


class IdentityTests(unittest.TestCase):
    def test_promise_and_cast(self):
        self.assertEqual(bb.IDENTITY["promise"],
                         "Every wish comes true — backwards.")
        for name in ("dadi_kamla", "kalu_crow", "the_banyan",
                     "peacock", "rotating_villager"):
            self.assertIn(name, bb.CAST)
            self.assertTrue(bb.CAST[name]["signature_item"])

    def test_human_rig_limitation_flagged(self):
        self.assertFalse(bb.CAST["dadi_kamla"]["renderable_now"])
        self.assertTrue(bb.CAST["dadi_kamla"]["artwork_needed"])
        self.assertFalse(bb.CAST["rotating_villager"]["renderable_now"])
        self.assertTrue(bb.CAST["kalu_crow"]["renderable_now"])
        self.assertTrue(bb.CAST["the_banyan"]["renderable_now"])

    def test_no_self_approval(self):
        self.assertFalse(bb.IDENTITY["publisher_eligible"])
        self.assertFalse(bb.PILOT["production_ready"])


class RotationTests(unittest.TestCase):
    def test_off_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(bb.plan_week("s")["enabled"])
            self.assertEqual(bb.catalog(), [])
        with mock.patch.dict(os.environ, {"ASTRA_BANYAN": "1"}):
            self.assertTrue(bb.plan_week("s")["enabled"])
            self.assertEqual(len(bb.catalog()), 12)

    def test_week_shares_and_no_adjacent_repeat(self):
        for seed in ("a", "b", "c", "2027-01-04"):
            slots = bb.plan_week(seed, enabled=True)["slots"]
            self.assertEqual(len(slots), 7)
            counts = {}
            for s in slots:
                counts[s["format"]] = counts.get(s["format"], 0) + 1
            self.assertEqual(counts, {"todays_wish": 3,
                                      "guess_the_backwards": 2,
                                      "dadis_story": 1, "festival_wish": 1})
            for x, y in zip(slots, slots[1:]):
                self.assertNotEqual(x["format"], y["format"])
                self.assertNotEqual(x["setting"], y["setting"])
            self.assertEqual(slots[4]["format"], "todays_wish")  # Friday
            self.assertEqual(len({s["wish"] for s in slots}), 7)

    def test_deterministic_and_history_bans(self):
        a = bb.plan_week("seed", enabled=True)
        self.assertEqual(a, bb.plan_week("seed", enabled=True))
        hist = [{"wish": s["wish"], "setting": s["setting"],
                 "hook_pattern": s["hook_pattern"]} for s in a["slots"][:3]]
        b = bb.plan_week("seed", history=hist, enabled=True)
        for s in b["slots"]:
            self.assertNotIn(s["wish"], {h["wish"] for h in hist})


class PilotTests(unittest.TestCase):
    def test_pilot_valid(self):
        v = bb.validate_episode(bb.PILOT)
        self.assertTrue(v["valid"], v)
        self.assertEqual(v["total_seconds"], 45.0)
        self.assertLessEqual(v["sfx_total"], 5)

    def test_captions_timed_and_short(self):
        cards = bb.pilot_captions()
        self.assertGreaterEqual(len(cards), 15)
        self.assertAlmostEqual(cards[-1]["end"], 45.0, places=1)
        for c in cards:
            self.assertLessEqual(len(c["text"].split()), 7)
            self.assertLess(c["start"], c["end"])

    def test_validator_fail_closed(self):
        bad = copy.deepcopy(bb.PILOT)
        bad["beats"][1]["narration"] += " Then Krishna appeared."
        self.assertFalse(bb.validate_episode(bad)["valid"])
        bad2 = copy.deepcopy(bb.PILOT)
        bad2["hook_spoken"] = "What if a tree granted wishes?"
        bad2["beats"][0]["narration"] = bad2["hook_spoken"]
        v = bb.validate_episode(bad2)
        self.assertIn("hook_must_be_statement", v["failures"])
        bad3 = copy.deepcopy(bb.PILOT)
        bad3["production_ready"] = True
        self.assertIn("self_approval_forbidden",
                      bb.validate_episode(bad3)["failures"])


class SeasonTests(unittest.TestCase):
    def test_season_valid_original(self):
        v = bb.validate_season()
        self.assertTrue(v["valid"], v)
        self.assertEqual(v["episodes"], 12)
        self.assertEqual(len({e["wish"] for e in bb.SEASON_1}), 12)


if __name__ == "__main__":
    unittest.main()
