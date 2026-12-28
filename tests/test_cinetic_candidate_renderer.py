import json
import tempfile
import unittest
import wave
from pathlib import Path

from astra_v2.cinetic_handoff import build_handoff_from_candidate
from tools.cinetic_candidate_renderer import parse_srt, render, _write_srt_from_astra_manifest, _write_srt_from_astra_manifest


class CineticCandidateRendererTests(unittest.TestCase):
    def test_parses_timed_captions_and_rejects_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            srt = Path(tmp) / "captions.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nSunlight arrives.\n\n2\n00:00:01,000 --> 00:00:02,000\nCharge begins to move.\n", encoding="utf-8")
            cues = parse_srt(srt)
            self.assertEqual(len(cues), 2)
            self.assertEqual(cues[1]["start"], 1.0)
            srt.write_text("1\n00:00:00,000 --> 00:00:01,500\nOne.\n\n2\n00:00:01,000 --> 00:00:02,000\nTwo.\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "overlapping"):
                parse_srt(srt)

    def test_astra_manifest_maps_scene_ids_to_exact_caption_boundaries(self):
        candidate = {
            "title": "Timing test", "premise": "A test premise.",
            "performance_scenes": [
                {"scene_id": "hook", "role": "curiosity_hook", "speech": "Sunlight reaches the cell."},
                {"scene_id": "explain", "role": "explanation", "speech": "Photons transfer energy to electrons."},
            ],
            "approved": False, "production_ready": False, "published": False,
        }
        handoff = build_handoff_from_candidate(candidate)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            handoff_path = root / "handoff.json"
            manifest_path = root / "captions.json"
            srt_path = root / "captions.srt"
            handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
            manifest_path.write_text(json.dumps({
                "burned_in": True,
                "caption_coverage_complete": True,
                "scene_caption_coverage_complete": True,
                "fps": 30,
                "captions": [
                    {"start": 0.0, "end": 1.2, "caption": "Sunlight reaches", "scene_id": "hook"},
                    {"start": 1.2, "end": 2.8, "caption": "the cell.", "scene_id": "hook"},
                    {"start": 2.8, "end": 4.5, "caption": "Photons transfer energy", "scene_id": "explain"},
                    {"start": 4.5, "end": 6.0, "caption": "to electrons.", "scene_id": "explain"},
                ],
            }), encoding="utf-8")
            timings = _write_srt_from_astra_manifest(manifest_path, handoff_path, srt_path)
            self.assertEqual(timings, [{"start": 0.0, "end": 2.8}, {"start": 2.8, "end": 6.0}])
            self.assertEqual(len(parse_srt(srt_path)), 4)
    def test_astra_manifest_maps_scene_ids_to_exact_caption_boundaries(self):
        candidate = {
            "title": "Timing test", "premise": "A test premise.",
            "performance_scenes": [
                {"scene_id": "hook", "role": "curiosity_hook", "speech": "Sunlight reaches the cell."},
                {"scene_id": "explain", "role": "explanation", "speech": "Photons transfer energy to electrons."},
            ],
            "approved": False, "production_ready": False, "published": False,
        }
        handoff = build_handoff_from_candidate(candidate)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            handoff_path = root / "handoff.json"
            manifest_path = root / "captions.json"
            srt_path = root / "captions.srt"
            handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
            manifest_path.write_text(json.dumps({
                "burned_in": True,
                "captions": [
                    {"start": 0.0, "end": 1.2, "caption": "Sunlight reaches", "scene_id": "hook"},
                    {"start": 1.2, "end": 2.8, "caption": "the cell.", "scene_id": "hook"},
                    {"start": 2.8, "end": 4.5, "caption": "Photons transfer energy", "scene_id": "explain"},
                    {"start": 4.5, "end": 6.0, "caption": "to electrons.", "scene_id": "explain"},
                ],
            }), encoding="utf-8")
            timings = _write_srt_from_astra_manifest(manifest_path, handoff_path, srt_path)
            self.assertEqual(timings, [{"start": 0.0, "end": 2.8}, {"start": 2.8, "end": 6.0}])
            self.assertEqual(len(parse_srt(srt_path)), 4)
    @unittest.skipUnless(__import__("os").environ.get("ASTRA_CINETIC_INTEGRATION") == "1",
                         "requires pinned Cinetic runtime and FFmpeg")
    def test_renders_handoff_with_audio_and_time_aligned_srt(self):
        repo = Path(__file__).resolve().parents[1]
        scripts = repo / "third_party/cinetic/skills/cinetic-studio/scripts"
        font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
        candidate = {
            "title": "Sunlight becomes electricity",
            "premise": "Photons transfer energy to electrons in a semiconductor.",
            "question": "What starts the flow?",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "Sunlight reaches the cell."},
                {"role": "explanation", "speech": "Photons transfer energy to electrons."},
            ],
            "research_sources": [],
            "approved": False, "production_ready": False, "published": False,
        }
        handoff = build_handoff_from_candidate(candidate)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            handoff_path = root / "handoff.json"
            audio = root / "narration.wav"
            srt = root / "captions.srt"
            output = root / "review.mp4"
            handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
            with wave.open(str(audio), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(16000)
                wav.writeframes(b"\0\0" * 16000 * 3)
            srt.write_text(
                "1\n00:00:00,000 --> 00:00:01,400\nSunlight reaches the cell.\n\n"
                "2\n00:00:01,400 --> 00:00:02,900\nPhotons transfer energy to electrons.\n",
                encoding="utf-8")
            report = render(handoff_path, audio, srt, output, scripts, font, scene_timings=[{"start": 0.0, "end": 1.4}, {"start": 1.4, "end": 3.0}])
            self.assertEqual(report["status"], "review_only_cinetic_render_pass")
            self.assertFalse(report["published"])
            self.assertEqual(report["video_codec"], "h264")
            self.assertEqual(report["audio_codec"], "aac")
            self.assertEqual(report["caption_cues"], 2)
            self.assertEqual(report["scene_timing_source"], "astra_caption_manifest_exact_scene_ids_and_timestamps")
            self.assertTrue(output.is_file())
            self.assertTrue(output.with_suffix(".render.json").is_file())


if __name__ == "__main__":
    unittest.main()
