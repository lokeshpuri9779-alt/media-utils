import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.bind_astra_caption_manifest import bind


class BindAstraCaptionManifestTests(unittest.TestCase):
    def _fixture(self, root):
        video = root / "source.mp4"
        video.write_bytes(b"finalized-encoded-mp4")
        manifest = root / "source.captions.json"
        manifest.write_text(json.dumps({
            "schema_version": 2, "fps": 30, "burned_in": True,
            "caption_coverage_complete": True,
            "scene_caption_coverage_complete": True,
            "captions": [
                {"scene_id": "scene_01", "start": 0.0, "end": 1.2,
                 "caption": "A complete caption."}
            ]
        }), encoding="utf-8")
        return manifest, video

    def test_binds_digest_for_legacy_caption_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest, video = self._fixture(Path(tmp))
            result = bind(manifest, video)
            saved = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(result["source_video_sha256"],
                             hashlib.sha256(video.read_bytes()).hexdigest())
            self.assertEqual(saved["source_video_sha256"], result["source_video_sha256"])
            self.assertEqual(result["caption_count"], 1)

    def test_preserves_matching_existing_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest, video = self._fixture(Path(tmp))
            data = json.loads(manifest.read_text(encoding="utf-8"))
            data["source_video_sha256"] = hashlib.sha256(video.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(data), encoding="utf-8")
            result = bind(manifest, video)
            self.assertEqual(result["source_video_sha256"], data["source_video_sha256"])

    def test_rejects_conflicting_existing_digest_without_overwriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest, video = self._fixture(Path(tmp))
            data = json.loads(manifest.read_text(encoding="utf-8"))
            data["source_video_sha256"] = "0" * 64
            manifest.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "existing_source_video_sha256_mismatch"):
                bind(manifest, video)
            saved = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(saved["source_video_sha256"], "0" * 64)

    def test_rejects_incomplete_caption_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest, video = self._fixture(Path(tmp))
            data = json.loads(manifest.read_text(encoding="utf-8"))
            data["scene_caption_coverage_complete"] = False
            manifest.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "review_prerequisites_failed"):
                bind(manifest, video)


if __name__ == "__main__":
    unittest.main()
