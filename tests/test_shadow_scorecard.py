import unittest

from astra_v2.shadow_scorecard import evaluate_shadow


def sample(brief=None, **kw):
    base = {"duration_s": 50.0, "median_frame_diff": 1.5,
            "mean_frame_diff": 2.4, "lufs": -14.1,
            "caption_transparent": True, "hook_first_2s": True,
            "cost_inr": 0}
    base.update(kw)
    if brief:
        base["paired_brief_id"] = brief
    return base


class ShadowScorecardTests(unittest.TestCase):
    def test_unpaired_samples_never_promote(self):
        a = [sample(median_frame_diff=0.01, duration_s=35.0,
                    caption_transparent=False) for _ in range(11)]
        r = evaluate_shadow(a, [sample()], lokesh_approved_sample=True)
        self.assertFalse(r["promotion_ready"])
        self.assertIn("paired_same_brief_samples_0_of_5",
                      r["promotion_blockers"])
        self.assertFalse(r["publisher_eligible"])

    def test_motion_ratio_and_loudness_parity(self):
        a = [sample(median_frame_diff=0.01, lufs=-14.1)]
        r = evaluate_shadow(a, [sample(median_frame_diff=1.548)])
        self.assertEqual(r["motion_ratio_b_over_a"], 154.8)
        self.assertTrue(r["loudness_parity"])

    def test_full_bar_promotes(self):
        a = [sample(f"brief{i}", median_frame_diff=0.02, duration_s=35.0,
                    caption_transparent=False) for i in range(5)]
        b = [sample(f"brief{i}") for i in range(5)]
        r = evaluate_shadow(a, b, lokesh_approved_sample=True)
        self.assertTrue(r["promotion_ready"], r["promotion_blockers"])

    def test_missing_approval_and_cost_block(self):
        a = [sample(f"brief{i}", median_frame_diff=0.02) for i in range(5)]
        b = [sample(f"brief{i}", cost_inr=None) for i in range(5)]
        r = evaluate_shadow(a, b)
        self.assertIn("lokesh_approved_sample_missing",
                      r["promotion_blockers"])
        self.assertIn("shadow_cost_not_verified_zero",
                      r["promotion_blockers"])

    def test_empty_input_fails_closed(self):
        r = evaluate_shadow([], [])
        self.assertFalse(r["promotion_ready"])
        self.assertIsNone(r["motion_ratio_b_over_a"])


if __name__ == "__main__":
    unittest.main()
