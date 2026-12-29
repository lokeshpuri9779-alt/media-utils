import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.agnes_clip_validation import ClipValidationError, probe_candidate


GOOD = {
    "format": {"duration": "8.25", "format_name": "mov,mp4,m4a,3gp,3g2,mj2"},
    "streams": [
        {"codec_type": "video", "codec_name": "h264", "width": 768, "height": 1152},
        {"codec_type": "audio", "codec_name": "aac"},
    ],
}


class AgnesClipValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "candidate.mp4"
        self.path.write_bytes(b"fake media bytes")

    def run_probe(self, payload=GOOD, returncode=0):
        result = type("Completed", (), {
            "returncode": returncode,
            "stdout": json.dumps(payload),
        })()
        with patch("astra_v2.agnes_clip_validation.subprocess.run", return_value=result):
            return probe_candidate(self.path)

    def test_accepts_bounded_portrait_candidate_but_not_publication(self):
        result = self.run_probe()
        self.assertTrue(result["valid"])
        self.assertEqual(result["duration_seconds"], 8.25)
        self.assertEqual(result["width"], 768)
        self.assertEqual(result["height"], 1152)
        self.assertFalse(result["publication_approved"])

    def test_rejects_non_local_url(self):
        with self.assertRaises(ClipValidationError):
            probe_candidate("https://cdn.example/video.mp4")

    def test_rejects_bad_probe_exit(self):
        with self.assertRaisesRegex(ClipValidationError, "rejected"):
            self.run_probe(returncode=1)

    def test_rejects_duration_over_limit(self):
        payload = {**GOOD, "format": {"duration": "16", "format_name": "mp4"}}
        with self.assertRaisesRegex(ClipValidationError, "duration"):
            self.run_probe(payload)

    def test_rejects_unsupported_codec(self):
        payload = json.loads(json.dumps(GOOD))
        payload["streams"][0]["codec_name"] = "mpeg4"
        with self.assertRaisesRegex(ClipValidationError, "codec"):
            self.run_probe(payload)

    def test_rejects_missing_video_stream(self):
        payload = {**GOOD, "streams": [{"codec_type": "audio", "codec_name": "aac"}]}
        with self.assertRaisesRegex(ClipValidationError, "exactly one video"):
            self.run_probe(payload)

    def test_rejects_invalid_metadata(self):
        result = type("Completed", (), {"returncode": 0, "stdout": "not-json"})()
        with patch("astra_v2.agnes_clip_validation.subprocess.run", return_value=result):
            with self.assertRaisesRegex(ClipValidationError, "invalid metadata"):
                probe_candidate(self.path)


if __name__ == "__main__":
    unittest.main()
