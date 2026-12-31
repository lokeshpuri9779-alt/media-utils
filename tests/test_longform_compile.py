import unittest

from astra_v2.longform_compile import (
    LONGFORM_PROFILE, LongformPlanError, banyan_season_episodes,
    build_plan, select_episodes, validate_episode,
    validate_measured_longform)


class LongformCompileTests(unittest.TestCase):
    def test_banyan_season_plan(self):
        plan = build_plan(banyan_season_episodes())
        self.assertGreaterEqual(len(plan["episode_ids"]), 8)
        self.assertTrue(480 <= plan["duration_s"] <= 720)
        self.assertEqual(plan["chapters"][0]["start_s"], 0.0)
        self.assertGreaterEqual(len(plan["chapters"]), 3)
        self.assertTrue(plan["chapter_lines"][0].startswith("0:00 "))
        self.assertFalse(plan["publisher_eligible"])
        self.assertTrue(plan["approval_required"])
        self.assertIn("backwards", plan["title"].lower())

    def test_deterministic_plan_id(self):
        a = build_plan(banyan_season_episodes())
        b = build_plan(list(reversed(banyan_season_episodes())))
        self.assertEqual(a["episode_ids"], b["episode_ids"])
        self.assertEqual(a["plan_id"], b["plan_id"])

    def test_missing_bridge_rejected(self):
        eps = banyan_season_episodes()
        for e in eps:
            e.pop("bridge_script")
        self.assertIn("missing_bridge_original_value",
                      validate_episode(eps[0]))
        with self.assertRaises(LongformPlanError):
            build_plan(eps)

    def test_retired_lane_and_rights(self):
        ep = dict(banyan_season_episodes()[0], lane="money",
                  rights_attested=False)
        issues = validate_episode(ep)
        self.assertIn("retired_lane", issues)
        self.assertIn("rights_not_attested", issues)

    def test_insufficient_episodes_fail_closed(self):
        with self.assertRaises(LongformPlanError):
            select_episodes(banyan_season_episodes()[:3])

    def test_qa_profile_16x9_decision(self):
        self.assertEqual((LONGFORM_PROFILE["width"],
                          LONGFORM_PROFILE["height"]), (1920, 1080))
        good = {"width": 1920, "height": 1080, "fps": 30.0,
                "duration_seconds": 600, "video_codec": "h264",
                "audio_codec": "aac", "integrated_lufs": -14.0,
                "true_peak_dbtp": -1.5}
        self.assertTrue(validate_measured_longform(good)["pass"])
        vertical = dict(good, width=1080, height=1920)
        verdict = validate_measured_longform(vertical)
        self.assertFalse(verdict["pass"])
        self.assertIn("width", verdict["failures"])
        short = dict(good, duration_seconds=300)
        self.assertIn("duration",
                      validate_measured_longform(short)["failures"])
        quiet = dict(good, integrated_lufs=None)
        self.assertIn("loudness",
                      validate_measured_longform(quiet)["failures"])


if __name__ == "__main__":
    unittest.main()
