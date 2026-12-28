import json
import tempfile
import unittest
from pathlib import Path

from tools.renderer_acceptance_gate import evaluate


class RendererAcceptanceGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.artifact = self.root / "sample.mp4"
        self.artifact.write_bytes(b"x" * 12000)
        self.srt = self.root / "captions.srt"
        self.srt.write_text(
            "1\n00:00:00,000 --> 00:00:01,000\nA REAL CAPTION\n",
            encoding="utf-8",
        )
        self.probe = {
            "format": {"duration": "4.0"},
            "streams": [
                {
                    "codec_type": "video", "codec_name": "h264",
                    "width": 1080, "height": 1920, "pix_fmt": "yuv420p",
                    "avg_frame_rate": "30/1",
                },
                {"codec_type": "audio", "codec_name": "aac"},
            ],
        }
        self.manifest = {
            "story_id": "science-001",
            "renderer": "ffmpeg_native",
            "caption_mode": "sidecar",
            "captions_path": str(self.srt),
            "sources": [{"title": "Primary source", "url": "https://example.org/source"}],
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_complete_ast ra_originated_portrait_package_passes(self):
        result = evaluate(self.probe, self.manifest, self.artifact)
        self.assertEqual(result["status"], "pass")
        self.assertTrue(result["eligible_for_review"])
        self.assertFalse(result["eligible_for_publish"])
        self.assertEqual(result["measurements"]["audio_stream_count"], 1)

    def test_silent_visual_smoke_is_blocked(self):
        silent = dict(self.probe)
        silent["streams"] = [self.probe["streams"][0]]
        result = evaluate(silent, self.manifest, self.artifact)
        self.assertIn("narration_audio_stream_required", result["issues"])
        self.assertFalse(result["eligible_for_review"])

    def test_missing_caption_sidecar_is_blocked(self):
        manifest = dict(self.manifest, captions_path=str(self.root / "missing.srt"))
        result = evaluate(self.probe, manifest, self.artifact)
        self.assertIn("caption_sidecar_missing", result["issues"])

    def test_missing_source_provenance_is_blocked(self):
        manifest = dict(self.manifest, sources=[])
        result = evaluate(self.probe, manifest, self.artifact)
        self.assertIn("source_provenance_required", result["issues"])

    def test_wrong_aspect_ratio_and_frame_rate_are_blocked(self):
        probe = json.loads(json.dumps(self.probe))
        probe["streams"][0]["width"] = 1920
        probe["streams"][0]["height"] = 1080
        probe["streams"][0]["avg_frame_rate"] = "25/1"
        result = evaluate(probe, self.manifest, self.artifact)
        self.assertIn("portrait_1080x1920_required", result["issues"])
        self.assertIn("30fps_required", result["issues"])

    def test_invalid_caption_mode_is_blocked(self):
        manifest = dict(self.manifest, caption_mode="none")
        result = evaluate(self.probe, manifest, self.artifact)
        self.assertIn("caption_mode_must_be_burned_in_or_sidecar", result["issues"])


if __name__ == "__main__":
    unittest.main()
