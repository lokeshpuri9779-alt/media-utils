import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from astra_v2.cinetic_handoff import build_handoff_from_candidate
from astra_v2.caption_short_pipeline import _write_scene_caption_manifest
from tools.cinetic_candidate_renderer import (
    _write_srt_from_astra_manifest,
    parse_srt,
    render_from_astra_mp4,
)


class CineticCandidateRendererTests(unittest.TestCase):
    def _candidate(self):
        return {
            "title": "Sunlight becomes electricity",
            "premise": "Photons transfer energy to electrons in a semiconductor.",
            "question": "What starts the flow?",
            "performance_scenes": [
                {"scene_id": "hook", "role": "curiosity_hook",
                 "speech": "Sunlight reaches the cell.",
                 "visual_prompt": "A solar cell receives sunlight; close-up of light reaching the panel."},
                {"scene_id": "explain", "role": "explanation",
                 "speech": "Photons transfer energy to electrons."},
            ],
            "research_sources": [],
            "approved": False, "production_ready": False, "published": False,
        }

    def _manifest(self):
        return {
            "fps": 30,
            "source_video_sha256": "0" * 64,
            "burned_in": True,
            "caption_coverage_complete": True,
            "scene_caption_coverage_complete": True,
            "captions": [
                {"start": 0.0, "end": 1.4, "caption": "Sunlight reaches the cell.", "scene_id": "hook"},
                {"start": 1.4, "end": 2.9, "caption": "Photons transfer energy to electrons.", "scene_id": "explain"},
            ],
        }

    def test_parses_timed_captions_and_rejects_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            srt = Path(tmp) / "captions.srt"
            srt.write_text(
                "1\\n00:00:00,000 --> 00:00:01,000\\nSunlight arrives.\\n\\n"
                "2\\n00:00:01,000 --> 00:00:02,000\\nCharge begins to move.\\n",
                encoding="utf-8")
            cues = parse_srt(srt)
            self.assertEqual(len(cues), 2)
            self.assertEqual(cues[1]["start"], 1.0)
            srt.write_text(
                "1\\n00:00:00,000 --> 00:00:01,500\\nOne.\\n\\n"
                "2\\n00:00:01,000 --> 00:00:02,000\\nTwo.\\n",
                encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "overlapping"):
                parse_srt(srt)

    def test_studio_scene_timeline_exports_exact_caption_sidecar(self):
        report = {
            "fps": 30, "duration": 6.0, "renderer": "studio-test",
            "caption_qa": {"status": "pass", "burned_in": True,
                           "covered_scenes": 2, "scene_count": 2},
            "scenes": [
                {"source_scene_id": "hook", "speech": "Sunlight reaches the cell.",
                 "start": 0.0, "end": 2.8},
                {"source_scene_id": "explain", "speech": "Photons transfer energy.",
                 "start": 2.8, "end": 6.0},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "astra-short.mp4"
            output.write_bytes(b"test-rendered-mp4-bytes")
            result = _write_scene_caption_manifest(str(output), report)
            sidecar = json.loads(output.with_suffix(".captions.json").read_text(encoding="utf-8"))
            self.assertEqual(result["scene_count"], 2)
            self.assertTrue(sidecar["caption_coverage_complete"])
            self.assertEqual(sidecar["captions"][1]["scene_id"], "explain")
            self.assertEqual(sidecar["captions"][1]["start"], 2.8)
            self.assertEqual(sidecar["source_video_sha256"],
                             hashlib.sha256(output.read_bytes()).hexdigest())

    def test_studio_scene_timeline_rejects_missing_source_scene_identity(self):
        report = {
            "fps": 30, "duration": 2.0, "renderer": "studio-test",
            "caption_qa": {"status": "pass", "burned_in": True,
                           "covered_scenes": 1, "scene_count": 1},
            "scenes": [{"speech": "A caption.", "start": 0.0, "end": 2.0}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "timeline_invalid"):
                _write_scene_caption_manifest(str(Path(tmp) / "astra.mp4"), report)

    def test_astra_manifest_maps_scene_ids_to_exact_caption_boundaries(self):
        handoff = build_handoff_from_candidate(self._candidate())
        self.assertEqual(handoff["scenes"][0]["visual_intent"],
                         "A solar cell receives sunlight; close-up of light reaching the panel.")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            handoff_path = root / "handoff.json"
            manifest_path = root / "captions.json"
            srt_path = root / "captions.srt"
            handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
            manifest_path.write_text(json.dumps(self._manifest()), encoding="utf-8")
            timings = _write_srt_from_astra_manifest(manifest_path, handoff_path, srt_path)
            self.assertEqual(timings, [
                {"start": 0.0, "end": 1.4},
                {"start": 1.4, "end": 2.9},
            ])
            self.assertEqual(len(parse_srt(srt_path)), 2)

    @unittest.skipUnless(__import__("os").environ.get("ASTRA_CINETIC_INTEGRATION") == "1",
                         "requires pinned Cinetic runtime and FFmpeg")
    def test_renders_from_source_mp4_audio_and_exact_astra_caption_timing(self):
        repo = Path(__file__).resolve().parents[1]
        scripts = repo / "third_party/cinetic/skills/cinetic-studio/scripts"
        font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
        handoff = build_handoff_from_candidate(self._candidate())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            handoff_path = root / "handoff.json"
            manifest_path = root / "captions.json"
            source_mp4 = root / "astra-source.mp4"
            output = root / "review.mp4"
            handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
            manifest_path.write_text(json.dumps(self._manifest()), encoding="utf-8")
            subprocess.run([
                "ffmpeg", "-hide_banner", "-v", "error", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=64x64:r=30:d=3",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=24000:duration=3",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-shortest", str(source_mp4),
            ], check=True)
            manifest = self._manifest()
            manifest["source_video_sha256"] = hashlib.sha256(source_mp4.read_bytes()).hexdigest()
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            report = render_from_astra_mp4(
                handoff_path, source_mp4, manifest_path, output, scripts, font)
            self.assertEqual(report["status"], "review_only_cinetic_render_pass")
            self.assertFalse(report["published"])
            self.assertEqual(report["video_codec"], "h264")
            self.assertEqual(report["audio_codec"], "aac")
            self.assertEqual(report["caption_cues"], 2)
            self.assertEqual(report["scene_timing_source"],
                             "astra_caption_manifest_exact_scene_ids_and_timestamps")
            self.assertTrue(output.is_file())
            self.assertTrue(output.with_suffix(".render.json").is_file())


if __name__ == "__main__":
    unittest.main()
