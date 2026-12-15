import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_duration_profiles import LEGACY_REVIEW, PUBLISHER_SHORT
from astra_v2.caption_short_pipeline import build


def candidate(profile_marker=True, profile=PUBLISHER_SHORT):
    value = {
        "content_id": "rayvan-profile-test",
        "content_type": "brain_puzzle",
        "title": "A Profile Routing Test",
        "question": "Would you follow the clue, or trust the first explanation?",
        "performance_scenes": [
            {"role": "challenge", "speech": "A short opening clue appears."},
            {"role": "thinking_pause", "speech": "Pause and consider what changed."},
            {"role": "answer", "speech": "The answer is hidden in plain sight."},
            {"role": "explanation", "speech": "The final detail explains the clue."},
        ],
        "approved": False,
        "production_ready": False,
        "published": False,
    }
    if profile_marker:
        value["caption_duration_profile"] = profile
    return value


class CaptionPipelineDurationProfileTests(unittest.TestCase):
    def test_explicit_publisher_profile_is_forwarded_to_renderer(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "candidate.json"
            source.write_text(json.dumps(candidate()), encoding="utf-8")
            with patch("astra_v2.caption_only_renderer.render_caption_video",
                       return_value={"duration_seconds": 55.0, "caption_duration_profile": PUBLISHER_SHORT}) as render:
                report = build(str(source), str(root / "out.mp4"))
            self.assertEqual(render.call_args.kwargs["duration_profile"], PUBLISHER_SHORT)
            self.assertFalse(report["approved"])
            self.assertFalse(report["production_ready"])
            self.assertFalse(report["published"])

    def test_missing_profile_uses_legacy_default(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "candidate.json"
            source.write_text(json.dumps(candidate(profile_marker=False)), encoding="utf-8")
            with patch("astra_v2.caption_only_renderer.render_caption_video",
                       return_value={"duration_seconds": 34.0}) as render:
                build(str(source), str(root / "out.mp4"))
            self.assertEqual(render.call_args.kwargs["duration_profile"], LEGACY_REVIEW)

    def test_invalid_explicit_profile_does_not_fall_back_to_legacy(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "candidate.json"
            source.write_text(json.dumps(candidate(profile=None)), encoding="utf-8")
            with patch("astra_v2.caption_only_renderer.render_caption_video") as render:
                with self.assertRaisesRegex(ValueError, "unsupported"):
                    build(str(source), str(root / "out.mp4"))
            render.assert_not_called()



def performance_candidate(profile=PUBLISHER_SHORT):
    roles = ["hook", "stakes", "attempt", "setback", "discovery", "climax", "payoff"]
    return {
        "kind": "performance_short_candidate",
        "format_profile": "shorts_v2_7scene",
        "caption_duration_profile": profile,
        "content_id": "rayvan-seven-scene-test",
        "title": "A Cinematic Seven Scene Test",
        "question": "Would you have spotted the clue?",
        "performance_scenes": [
            {"role": role, "speech": f"The story advances during the {role}."}
            for role in roles
        ],
        "approved": False,
        "production_ready": False,
        "eligible_for_automatic_publishing": False,
        "published": False,
    }


class PerformanceShortStudioRoutingTests(unittest.TestCase):
    def test_seven_scene_candidate_uses_cinematic_studio_renderer(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "candidate.json"
            source.write_text(json.dumps(performance_candidate()), encoding="utf-8")
            with patch("astra_v2.performance_short_contract.renderer_outline_from_story",
                       return_value={"outline": "validated"}), \
                 patch("astra_v2.performance_short_contract.validate_short_outline",
                       return_value={"valid": True}), \
                 patch("studio_renderer.render_short", return_value={
                     "duration": 55.0, "caption_qa": {"status": "pass"}
                 }) as render, \
                 patch("astra_v2.caption_only_renderer._verify_mp4_streams") as verify:
                report = build(str(source), str(root / "out.mp4"), voice="af_bella", speed=1.08)

            rendered_candidate = render.call_args.args[0]
            self.assertEqual(rendered_candidate["voice_profile"], "af_bella")
            self.assertEqual(rendered_candidate["voice_speed"], 1.08)
            self.assertTrue(rendered_candidate["performance_scenes"][-1]["speech"].endswith(
                "Would you have spotted the clue?"))
            self.assertEqual(report["render_path"], "studio_cinematic_seven_scene")
            self.assertEqual(report["caption_duration_profile"], PUBLISHER_SHORT)
            self.assertEqual(report["duration_profile_check"]["duration_seconds"], 55.0)
            self.assertFalse(report["approved"])
            self.assertFalse(report["production_ready"])
            self.assertFalse(report["publisher_eligible"])
            self.assertFalse(report["published"])
            verify.assert_called_once()

    def test_seven_scene_candidate_rejects_static_legacy_duration_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "candidate.json"
            source.write_text(json.dumps(performance_candidate(LEGACY_REVIEW)), encoding="utf-8")
            with patch("studio_renderer.render_short") as render:
                with self.assertRaisesRegex(ValueError, "require publisher duration profile"):
                    build(str(source), str(root / "out.mp4"))
            render.assert_not_called()

    def test_seven_scene_candidate_rejects_failed_caption_qa(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "candidate.json"
            source.write_text(json.dumps(performance_candidate()), encoding="utf-8")
            with patch("astra_v2.performance_short_contract.renderer_outline_from_story",
                       return_value={"outline": "validated"}), \
                 patch("astra_v2.performance_short_contract.validate_short_outline",
                       return_value={"valid": True}), \
                 patch("studio_renderer.render_short", return_value={
                     "duration": 55.0, "caption_qa": {"status": "fail"}
                 }):
                with self.assertRaisesRegex(ValueError, "caption QA did not pass"):
                    build(str(source), str(root / "out.mp4"))

    def test_seven_scene_candidate_rejects_out_of_range_encoded_duration(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "candidate.json"
            source.write_text(json.dumps(performance_candidate()), encoding="utf-8")
            with patch("astra_v2.performance_short_contract.renderer_outline_from_story",
                       return_value={"outline": "validated"}), \
                 patch("astra_v2.performance_short_contract.validate_short_outline",
                       return_value={"valid": True}), \
                 patch("studio_renderer.render_short", return_value={
                     "duration": 60.0, "caption_qa": {"status": "pass"}
                 }):
                with self.assertRaisesRegex(ValueError, "rendered_duration_out_of_range"):
                    build(str(source), str(root / "out.mp4"))


if __name__ == "__main__":
    unittest.main()
