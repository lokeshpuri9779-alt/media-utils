import hashlib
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
            "artifact_sha256": hashlib.sha256(self.artifact.read_bytes()).hexdigest(),
            "caption_mode": "sidecar",
            "captions_path": str(self.srt),
            "sources": [{"title": "Primary source", "url": "https://example.org/source"}],
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_complete_astra_originated_portrait_package_passes(self):
        result = evaluate(self.probe, self.manifest, self.artifact)
        self.assertEqual(result["status"], "pass")
        self.assertTrue(result["eligible_for_review"])
        self.assertFalse(result["eligible_for_publish"])
        self.assertEqual(result["measurements"]["audio_stream_count"], 1)
        self.assertEqual(result["measurements"]["artifact_sha256"], self.manifest["artifact_sha256"])

    def test_exactly_60_seconds_is_rejected(self):
        probe = json.loads(json.dumps(self.probe))
        probe["format"]["duration"] = "60.0"
        result = evaluate(probe, self.manifest, self.artifact)
        self.assertIn("short_duration_must_be_strictly_under_60_seconds", result["issues"])
        self.assertFalse(result["eligible_for_review"])

    def test_duration_over_60_seconds_is_blocked(self):
        probe = json.loads(json.dumps(self.probe))
        probe["format"]["duration"] = "60.001"
        result = evaluate(probe, self.manifest, self.artifact)
        self.assertIn("short_duration_must_be_strictly_under_60_seconds", result["issues"])
        self.assertFalse(result["eligible_for_review"])

    def test_duration_just_below_60_seconds_passes(self):
        probe = json.loads(json.dumps(self.probe))
        probe["format"]["duration"] = "59.999"
        result = evaluate(probe, self.manifest, self.artifact)
        self.assertNotIn("short_duration_must_be_strictly_under_60_seconds", result["issues"])
        self.assertTrue(result["eligible_for_review"])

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

    def test_malformed_caption_timing_is_blocked(self):
        self.srt.write_text("1\n00:00:02,000 --> 00:00:01,000\nBAD TIMING\n", encoding="utf-8")
        result = evaluate(self.probe, self.manifest, self.artifact)
        self.assertIn("caption_timing_invalid", result["issues"])

    def test_caption_beyond_video_duration_is_blocked(self):
        self.srt.write_text("1\n00:00:03,500 --> 00:00:04,500\nTOO LONG\n", encoding="utf-8")
        result = evaluate(self.probe, self.manifest, self.artifact)
        self.assertIn("caption_exceeds_video_duration", result["issues"])

    def test_missing_source_provenance_is_blocked(self):
        manifest = dict(self.manifest, sources=[])
        result = evaluate(self.probe, manifest, self.artifact)
        self.assertIn("source_provenance_required", result["issues"])

    def test_explicit_nonfactual_creative_lane_can_be_reviewed_without_sources(self):
        manifest = dict(self.manifest, sources=[], source_policy="creative_nonfactual_exempt",
            editorial_evidence={"classification":"creative_lane","source_context_status":"not_applicable",
            "human_fact_check_required":False,"publication_blocked":False})
        result = evaluate(self.probe, manifest, self.artifact)
        self.assertEqual(result["status"], "pass")
        self.assertFalse(result["eligible_for_publish"])

    def test_factual_lane_cannot_claim_creative_source_exemption(self):
        manifest = dict(self.manifest, sources=[], source_policy="creative_nonfactual_exempt",
            editorial_evidence={"classification":"factual_lane","source_context_status":"not_applicable",
            "human_fact_check_required":False,"publication_blocked":False})
        result = evaluate(self.probe, manifest, self.artifact)
        self.assertIn("source_provenance_required", result["issues"])

    def test_non_http_source_is_blocked(self):
        manifest = dict(self.manifest, sources=[{"title": "Bad", "url": "file:///private"}])
        result = evaluate(self.probe, manifest, self.artifact)
        self.assertIn("each_source_requires_title_and_http_url", result["issues"])

    def test_artifact_hash_mismatch_is_blocked(self):
        manifest = dict(self.manifest, artifact_sha256="0" * 64)
        result = evaluate(self.probe, manifest, self.artifact)
        self.assertIn("artifact_sha256_mismatch", result["issues"])

    def test_artifact_hash_is_required(self):
        manifest = dict(self.manifest)
        manifest.pop("artifact_sha256")
        result = evaluate(self.probe, manifest, self.artifact)
        self.assertIn("artifact_sha256_required", result["issues"])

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
