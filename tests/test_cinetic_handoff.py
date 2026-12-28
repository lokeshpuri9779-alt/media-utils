import json
import tempfile
import unittest
from pathlib import Path

from astra_v2.cinetic_handoff import build_handoff, build_handoff_from_candidate, write_candidate_handoff, write_handoff, SCHEMA


class CineticHandoffTests(unittest.TestCase):
    def setUp(self):
        self.story = {
            "title": "How solar cells turn light into electricity",
            "genre": "science",
            "hook": "Light becomes current.",
            "question": "How does a solar cell work?",
            "answer": "Photons free charge carriers in a semiconductor.",
            "sources": [{
                "title": "NREL solar photovoltaics",
                "publisher": "NREL",
                "url": "https://www.nrel.gov/research/re-photovoltaics.html",
                "verification_status": "editorially_verified",
            }],
        }
        self.plan = [
            {"headline": "LIGHT ARRIVES", "speech": "Sunlight reaches the cell.",
             "visual": "A narrow beam enters a layered semiconductor.", "label": "PHOTONS",
             "sub": "Energy arrives", "min_duration": 2.0},
            {"headline": "CHARGE MOVES", "speech": "The material separates electric charge.",
             "visual": "Positive and negative charge carriers move in opposite directions.",
             "label": "CURRENT", "sub": "A circuit can use the energy", "min_duration": 3.0},
        ]

    def test_builds_portrait_review_only_handoff(self):
        handoff = build_handoff(self.story, self.plan, narration_path="voice/narration.wav")
        self.assertEqual(handoff["schema"], SCHEMA)
        self.assertEqual(handoff["output"], {
            "width": 1080, "height": 1920, "fps": 30,
            "video_codec": "h264", "audio_codec": "aac"})
        self.assertEqual(len(handoff["scenes"]), 2)
        self.assertEqual(handoff["scenes"][1]["scene_id"], "scene-02")
        self.assertEqual(handoff["audio"]["narration_path"], "voice/narration.wav")
        self.assertEqual(handoff["status"], "review_only_cinematic_handoff")

    def test_rejects_missing_copy_or_untrusted_source_scheme(self):
        bad = [dict(self.plan[0], speech="")]
        with self.assertRaisesRegex(ValueError, "speech_required"):
            build_handoff(self.story, bad)
        bad_story = dict(self.story, sources=[{"url": "file:///etc/passwd"}])
        with self.assertRaisesRegex(ValueError, "url_must_be_http"):
            build_handoff(bad_story, self.plan)

    def test_rejects_non_finite_scene_duration(self):
        import math
        bad = [dict(self.plan[0], min_duration=math.nan)]
        with self.assertRaisesRegex(ValueError, 'duration_invalid'):
            build_handoff(self.story, bad)

    def test_adapts_real_review_candidate_without_inventing_scene_assets(self):
        candidate = {
            "content_id": "rayvan-test123",
            "title": "A simple solar cell explainer",
            "premise": "Photons can free charge carriers in a semiconductor.",
            "question": "What happens next?",
            "lane": "science_explained",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "Sunlight reaches the solar cell."},
                {"role": "explanation", "speech": "Photons transfer energy to electrons."},
            ],
            "research_sources": [],
            "approved": False,
            "production_ready": False,
            "published": False,
        }
        handoff = build_handoff_from_candidate(candidate, narration_path="voice/narration.wav")
        self.assertEqual(handoff["story"]["title"], candidate["title"])
        self.assertEqual(handoff["scenes"][0]["narration"], candidate["performance_scenes"][0]["speech"])
        self.assertIn(candidate["performance_scenes"][0]["speech"], handoff["scenes"][0]["visual_intent"])
        self.assertEqual(handoff["scenes"][1]["scene_id"], "scene-02")
        self.assertEqual(handoff["story"]["sources"], [])
        self.assertEqual(handoff["status"], "review_only_cinematic_handoff")

    def test_candidate_adapter_rejects_publishable_or_incomplete_candidate(self):
        candidate = {
            "title": "A review story", "premise": "A sufficiently detailed premise.",
            "performance_scenes": [{"role": "hook", "speech": "A spoken line."}],
            "approved": True, "production_ready": False, "published": False,
        }
        with self.assertRaisesRegex(ValueError, "approved_false"):
            build_handoff_from_candidate(candidate)
        candidate["approved"] = False
        candidate["performance_scenes"] = [{"role": "hook", "speech": ""}]
        with self.assertRaisesRegex(ValueError, "speech_required"):
            build_handoff_from_candidate(candidate)

    def test_writes_candidate_json_and_editorial_brief(self):
        candidate = {
            "title": "A solar cell explainer",
            "premise": "Photons transfer energy to electrons in a semiconductor.",
            "question": "How does current begin?",
            "lane": "science_explained",
            "performance_scenes": [
                {"role": "curiosity_hook", "speech": "Sunlight reaches the cell."},
                {"role": "explanation", "speech": "Photons transfer energy to electrons."},
            ],
            "research_sources": [],
            "approved": False, "production_ready": False, "published": False,
        }
        with tempfile.TemporaryDirectory() as tmp:
            result = write_candidate_handoff(candidate, Path(tmp) / "candidate")
            self.assertFalse(result["published"])
            document = json.loads(Path(result["json"]).read_text(encoding="utf-8"))
            brief = Path(result["brief"]).read_text(encoding="utf-8")
            self.assertEqual(document["scenes"][0]["narration"], candidate["performance_scenes"][0]["speech"])
            self.assertIn("Review-only. Do not publish.", brief)
            with self.assertRaisesRegex(FileExistsError, "already_exists"):
                write_candidate_handoff(candidate, Path(tmp) / "candidate")

    def test_write_outputs_are_non_overwriting_and_no_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = write_handoff(self.story, self.plan, Path(tmp) / "handoff")
            self.assertFalse(result["published"])
            self.assertTrue(Path(result["json"]).is_file())
            self.assertTrue(Path(result["brief"]).is_file())
            doc = json.loads(Path(result["json"]).read_text(encoding="utf-8"))
            self.assertEqual(doc["scenes"][0]["headline"], "LIGHT ARRIVES")
            with self.assertRaisesRegex(FileExistsError, "already_exists"):
                write_handoff(self.story, self.plan, Path(tmp) / "handoff")


if __name__ == "__main__":
    unittest.main()
