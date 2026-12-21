import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_duration_profiles import PUBLISHER_ANY_DURATION, PUBLISHER_SHORT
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
            self.assertEqual(
                render.call_args.kwargs["scene_narrations"],
                [
                    {"scene_index": 1, "scene_id": "scene_01", "text": "A short opening clue appears."},
                    {"scene_index": 2, "scene_id": "scene_02", "text": "Pause and consider what changed."},
                    {"scene_index": 3, "scene_id": "scene_03", "text": "The answer is hidden in plain sight."},
                    {"scene_index": 4, "scene_id": "scene_04", "text": "The final detail explains the clue."},
                ],
            )
            self.assertFalse(report["approved"])
            self.assertFalse(report["production_ready"])
            self.assertFalse(report["published"])

    def test_missing_profile_uses_flexible_publisher_default(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "candidate.json"
            source.write_text(json.dumps(candidate(profile_marker=False)), encoding="utf-8")
            with patch("astra_v2.caption_only_renderer.render_caption_video",
                       return_value={"duration_seconds": 34.0}) as render:
                build(str(source), str(root / "out.mp4"))
            self.assertEqual(render.call_args.kwargs["duration_profile"], PUBLISHER_ANY_DURATION)

    def test_invalid_explicit_profile_does_not_fall_back_to_legacy(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "candidate.json"
            source.write_text(json.dumps(candidate(profile=None)), encoding="utf-8")
            with patch("astra_v2.caption_only_renderer.render_caption_video") as render:
                with self.assertRaisesRegex(ValueError, "unsupported"):
                    build(str(source), str(root / "out.mp4"))
            render.assert_not_called()


if __name__ == "__main__":
    unittest.main()
