import json
import tempfile
import unittest
from pathlib import Path

from astra_v2.cinetic_handoff import build_handoff, write_handoff, SCHEMA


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
