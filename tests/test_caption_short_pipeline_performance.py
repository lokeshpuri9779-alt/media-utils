import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_duration_profiles import PUBLISHER_ANY_DURATION
from astra_v2.caption_short_pipeline import build


def performance_candidate():
    roles = ["hook", "stakes", "attempt", "setback", "discovery", "climax", "payoff"]
    return {
        "kind": "performance_short_candidate",
        "format_profile": "shorts_v2_7scene",
        "caption_duration_profile": PUBLISHER_ANY_DURATION,
        "content_id": "review-only-performance-test",
        "title": "A seven-scene review test",
        "question": "Would you have noticed the clue?",
        "performance_premise": {
            "central_conflict": "A locked lantern hides a path.",
            "failed_attempt": "The first key does not turn.",
            "causal_discovery": "The lantern light reveals a second key.",
            "resolution": "The second key opens the path.",
        },
        "character_bible": "A small red fox with a cream chest and bright eyes.",
        "performance_scorecard": {
            "originality": 22, "hook": 18, "emotional_payoff": 13,
            "progression": 13, "visual_clarity": 13, "audience_fit": 9,
        },
        "performance_hard_failures": [],
        "performance_scenes": [
            {"role": role, "speech": f"The story moves through the {role}."}
            for role in roles
        ],
        "approved": False,
        "production_ready": False,
        "eligible_for_automatic_publishing": False,
        "published": False,
    }


class PerformanceStoryReviewRoutingTests(unittest.TestCase):
    def test_performance_story_uses_studio_and_remains_review_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "candidate.json"
            source.write_text(json.dumps(performance_candidate()), encoding="utf-8")
            with patch("astra_v2.performance_short_contract.renderer_outline_from_story",
                       return_value={"outline": "validated"}), \
                 patch("astra_v2.performance_short_contract.validate_short_outline",
                       return_value={"valid": True}), \
                 patch("studio_renderer.render_short", return_value={
                     "duration": 37.25, "caption_qa": {"status": "pass"}
                 }) as render, \
                 patch("astra_v2.caption_only_renderer._verify_mp4_streams") as verify:
                report = build(str(source), str(root / "out.mp4"), voice="af_bella", speed=1.08)

            rendered = render.call_args.args[0]
            self.assertEqual(rendered["voice_profile"], "af_bella")
            self.assertEqual(rendered["voice_speed"], 1.08)
            self.assertIn("Would you have noticed the clue?", rendered["performance_scenes"][-1]["speech"])
            self.assertEqual(report["render_path"], "studio_performance_story")
            self.assertEqual(report["scene_count"], 7)
            self.assertEqual(report["duration_profile_check"]["duration_seconds"], 37.25)
            self.assertFalse(report["approved"])
            self.assertFalse(report["production_ready"])
            self.assertFalse(report["publisher_eligible"])
            self.assertFalse(report["published"])
            self.assertEqual(report["next_action"], "human_review")
            verify.assert_called_once()
            saved = json.loads((root / "out.review.json").read_text(encoding="utf-8"))
            self.assertFalse(saved["published"])

    def test_performance_story_rejects_missing_review_only_flag(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            candidate = performance_candidate()
            candidate["published"] = True
            source = root / "candidate.json"
            source.write_text(json.dumps(candidate), encoding="utf-8")
            with patch("studio_renderer.render_short") as render:
                with self.assertRaisesRegex(ValueError, "published=false"):
                    build(str(source), str(root / "out.mp4"))
            render.assert_not_called()

    def test_performance_story_rejects_caption_qa_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "candidate.json"
            source.write_text(json.dumps(performance_candidate()), encoding="utf-8")
            with patch("astra_v2.performance_short_contract.renderer_outline_from_story",
                       return_value={"outline": "validated"}), \
                 patch("astra_v2.performance_short_contract.validate_short_outline",
                       return_value={"valid": True}), \
                 patch("studio_renderer.render_short", return_value={
                     "duration": 37.25, "caption_qa": {"status": "fail"}
                 }):
                with self.assertRaisesRegex(ValueError, "caption QA did not pass"):
                    build(str(source), str(root / "out.mp4"))

    def test_performance_story_rejects_fixed_profile_duration_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            candidate = performance_candidate()
            candidate["caption_duration_profile"] = "publisher_short_50_60_v1"
            source = root / "candidate.json"
            source.write_text(json.dumps(candidate), encoding="utf-8")
            with patch("astra_v2.performance_short_contract.renderer_outline_from_story",
                       return_value={"outline": "validated"}), \
                 patch("astra_v2.performance_short_contract.validate_short_outline",
                       return_value={"valid": True}), \
                 patch("studio_renderer.render_short", return_value={
                     "duration": 37.25, "caption_qa": {"status": "pass"}
                 }), \
                 patch("astra_v2.caption_only_renderer._verify_mp4_streams"):
                with self.assertRaisesRegex(ValueError, "outside its declared duration profile"):
                    build(str(source), str(root / "out.mp4"))


if __name__ == "__main__":
    unittest.main()
