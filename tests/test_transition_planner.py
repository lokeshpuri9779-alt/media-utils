"""Deterministic fiction transition planner: rules, fallback, xfade."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from astra_v2.transition_planner import (
    ENV_FLAG, TransitionPlan, annotate_plan, apply_easing, blend_alpha,
    build_xfade_chain, plan_sequence, plan_transition, transitions_enabled,
    xfade_filter)

BEAT = {"story_environment": "forest", "mood": "calm",
        "director_energy": 0.5, "duration": 6.0}


def beat(**over):
    return {**BEAT, **over}


class RuleCoverageTests(unittest.TestCase):
    def plan(self, prev, nxt):
        return plan_transition(prev, nxt, enabled=True)

    def test_disabled_by_default_is_hard_cut(self):
        plan = plan_transition(beat(), beat(story_environment="cave"))
        self.assertEqual((plan.kind, plan.duration_frames), ("cut", 0))
        self.assertFalse(transitions_enabled({}))
        self.assertTrue(transitions_enabled({ENV_FLAG: "1"}))
        self.assertFalse(transitions_enabled({ENV_FLAG: "yes"}))

    def test_major_time_skip_fades(self):
        plan = self.plan(beat(), beat(time_skip="next_day"))
        self.assertEqual((plan.kind, plan.duration_frames, plan.easing),
                         ("fade", 15, "ease_in_out"))
        self.assertEqual(plan.xfade_name, "fadeblack")

    def test_minor_time_skip_dissolves(self):
        plan = self.plan(beat(), beat(time_skip=600))
        self.assertEqual((plan.kind, plan.duration_frames), ("dissolve", 12))

    def test_location_change_dissolves_or_slides_when_intense(self):
        calm = self.plan(beat(), beat(story_environment="cave"))
        self.assertEqual((calm.kind, calm.duration_frames), ("dissolve", 12))
        hot = self.plan(beat(), beat(story_environment="cave",
                                     director_energy=0.9))
        self.assertEqual((hot.kind, hot.duration_frames, hot.easing),
                         ("slide", 9, "ease_out"))

    def test_mood_contrast_zooms(self):
        plan = self.plan(beat(), beat(mood="tense"))
        self.assertEqual((plan.kind, plan.duration_frames, plan.easing),
                         ("zoom", 10, "ease_in"))

    def test_intensity_spike_is_action_cut(self):
        plan = self.plan(beat(director_energy=0.4),
                         beat(director_energy=0.8, mood="joyful"))
        self.assertEqual(plan.kind, "cut")
        self.assertEqual(plan.reason, "intensity_spike_action_cut")

    def test_calm_resolution_fades(self):
        plan = self.plan(beat(mood="joyful"),
                         beat(mood="joyful", director_role="resolution",
                              director_energy=0.45))
        self.assertEqual((plan.kind, plan.duration_frames), ("fade", 12))

    def test_same_location_short_dissolve(self):
        plan = self.plan(beat(), beat())
        self.assertEqual((plan.kind, plan.duration_frames), ("dissolve", 6))

    def test_no_signal_is_cut(self):
        bare = {"duration": 6.0}
        self.assertEqual(self.plan(bare, dict(bare)).kind, "cut")

    def test_duration_capped_by_short_beat(self):
        plan = self.plan(beat(duration=0.9),
                         beat(story_environment="cave", duration=0.9))
        # 0.9s = 27 frames; cap is a third = 9.
        self.assertEqual(plan.duration_frames, 9)

    def test_too_short_beat_falls_back_to_cut(self):
        plan = self.plan(beat(duration=0.2),
                         beat(story_environment="cave", duration=0.2))
        self.assertEqual(plan.kind, "cut")


class FallbackAndDeterminismTests(unittest.TestCase):
    def test_invalid_inputs_fall_back_never_raise(self):
        for prev, nxt in [(None, beat()), (beat(), "x"), (42, []),
                          (beat(director_energy=7), beat()),
                          (beat(), beat(director_energy=float("nan")))]:
            plan = plan_transition(prev, nxt, enabled=True)
            self.assertEqual(plan.kind, "cut", (prev, nxt))
        self.assertEqual(plan_transition(beat(), beat(), fps=0,
                                         enabled=True).kind, "cut")
        self.assertEqual(plan_transition(beat(), beat(), fps="30",
                                         enabled=True).kind, "cut")

    def test_deterministic(self):
        beats = [beat(), beat(story_environment="cave", mood="tense"),
                 beat(story_environment="cave", time_skip=True)]
        first = plan_sequence(beats, enabled=True)
        for _ in range(5):
            self.assertEqual(plan_sequence(beats, enabled=True), first)
        self.assertEqual(len(first), 2)

    def test_annotate_plan_seam(self):
        beats = [beat(), beat(story_environment="cave")]
        plain = annotate_plan(beats)  # default: current contract untouched
        self.assertEqual(plain, beats)
        self.assertNotIn("transition_in", plain[1])
        marked = annotate_plan(beats, enabled=True)
        self.assertNotIn("transition_in", marked[0])
        self.assertEqual(marked[1]["transition_in"]["kind"], "dissolve")
        self.assertNotIn("transition_in", beats[1])  # inputs not mutated

    def test_easing_and_blend_alpha(self):
        self.assertEqual(apply_easing("ease_in_out", 0.5), 0.5)
        self.assertEqual(apply_easing("ease_in", 2), 1.0)
        self.assertEqual(apply_easing("bogus", 0.25), 0.25)
        plan = TransitionPlan("dissolve", 6, "linear", 30, "t")
        self.assertAlmostEqual(blend_alpha(plan, 0), 1 / 6)
        self.assertEqual(blend_alpha(plan, 99), 1.0)
        self.assertEqual(blend_alpha(TransitionPlan(), 0), 1.0)


class XfadeAdapterTests(unittest.TestCase):
    def test_xfade_string(self):
        plan = plan_transition(beat(), beat(story_environment="cave"),
                               enabled=True)
        self.assertEqual(xfade_filter(plan, 5.6),
                         "xfade=transition=dissolve:duration=0.4:offset=5.6")
        self.assertIsNone(xfade_filter(TransitionPlan(), 1.0))
        self.assertIsNone(xfade_filter(plan, -1))
        self.assertIsNone(xfade_filter(plan, float("inf")))
        self.assertIsNone(xfade_filter("nope", 1.0))

    def test_chain_offsets_account_for_overlap(self):
        beats = [beat(duration=6.0), beat(story_environment="cave",
                                          duration=6.0),
                 beat(story_environment="cave", duration=6.0)]
        plans = plan_sequence(beats, enabled=True)  # dissolve .4, dissolve .2
        chain = build_xfade_chain([6.0, 6.0, 6.0], plans)
        self.assertEqual(
            chain,
            "[0:v][1:v]xfade=transition=dissolve:duration=0.4:offset=5.6[vx0];"
            "[vx0][2:v]xfade=transition=dissolve:duration=0.2:offset=11.4[vout]")

    def test_chain_invalid_inputs(self):
        plan = TransitionPlan("dissolve", 12, "ease_in_out", 30, "t")
        self.assertIsNone(build_xfade_chain([6.0], []))
        self.assertIsNone(build_xfade_chain([6.0, 6.0], []))
        self.assertIsNone(build_xfade_chain([6.0, 0.3], [plan]))
        self.assertIsNone(build_xfade_chain([6.0, "x"], [plan]))
        self.assertIsNone(build_xfade_chain([6.0, 6.0], ["x"]))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not available")
    def test_synthetic_ffmpeg_xfade_run(self):
        # Three 1080x1920@30 colour segments joined by the planned chain,
        # including one hard cut, must encode to the expected duration.
        beats = [beat(duration=2.0),
                 beat(story_environment="cave", duration=2.0),
                 beat(story_environment="cave", mood="joyful",
                      director_energy=0.95, duration=2.0)]
        plans = plan_sequence(beats, enabled=True)
        chain = build_xfade_chain([2.0, 2.0, 2.0], plans)
        self.assertIsNotNone(chain)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.mp4"
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
            for colour in ("red", "green", "blue"):
                cmd += ["-f", "lavfi", "-i",
                        f"color=c={colour}:s=1080x1920:r=30:d=2"]
            cmd += ["-filter_complex", chain, "-map", "[vout]",
                    "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", str(out)]
            subprocess.run(cmd, check=True, timeout=120)
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries",
                 "stream=width,height,r_frame_rate:format=duration",
                 "-of", "csv=p=0", str(out)],
                check=True, capture_output=True, text=True, timeout=60)
            self.assertIn("1080,1920,30/1", probe.stdout)
            duration = float(probe.stdout.strip().splitlines()[-1])
            expected = 6.0 - sum(p.duration_seconds for p in plans
                                 if p.kind != "cut")
            self.assertAlmostEqual(duration, expected, delta=0.1)


if __name__ == "__main__":
    unittest.main()
