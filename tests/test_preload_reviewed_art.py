"""Opt-in approved-art preload requires paired backgrounds for character overlays."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from astra_v2.preload_reviewed_art import attach_reviewed_art


class PreloadReviewedArtTests(unittest.TestCase):
    def _assets(self, root):
        folder = root / "art" / "assets"
        folder.mkdir(parents=True)
        bg = folder / "scene.png"
        Image.new("RGB", (540, 960), (80, 120, 170)).save(bg)
        character = folder / "character.png"
        Image.new("RGBA", (512, 512), (0, 0, 0, 0)).save(character)
        bg_row = {
            "id": "approved-test-001", "status": "approved",
            "category": "background", "story_content_id": "test",
            "scene_id": "001", "sha256": hashlib.sha256(bg.read_bytes()).hexdigest(),
            "path": "art/assets/scene.png", "tags": []
        }
        char_row = {
            "id": "approved-character-001", "status": "approved",
            "category": "character", "story_content_id": "test",
            "scene_id": "001", "sha256": hashlib.sha256(character.read_bytes()).hexdigest(),
            "path": "art/assets/character.png", "tags": ["fox"],
            "background_plate_character_free": True,
            "background_artwork_asset_id": bg_row["id"],
            "background_sha256": bg_row["sha256"],
        }
        bg_manifest = root / "art" / "background-manifest.json"
        char_manifest = root / "art" / "character-manifest.json"
        bg_manifest.write_text(json.dumps({"assets": [bg_row]}))
        char_manifest.write_text(json.dumps({"assets": [char_row]}))
        return bg_manifest, char_manifest

    def test_disabled_is_noop(self):
        story = {"content_id": "test", "story_beats": [{"speech": "Fox."}]}
        self.assertIs(attach_reviewed_art(story, environ={}), story)

    def test_exact_complete_approved_art_attaches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bg_manifest, _ = self._assets(root)
            story = {"content_id": "test", "story_beats": [{"speech": "Fox."}]}
            result = attach_reviewed_art(story, environ={
                "ASTRA_PRELOAD_REVIEWED_ART_MANIFEST": str(bg_manifest)})
            self.assertEqual(result["reviewed_art_manifest"], str(bg_manifest))
            self.assertNotIn("reviewed_art_manifest", story)

    def test_character_manifest_requires_exact_background_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, char_manifest = self._assets(root)
            story = {"content_id": "test", "story_beats": [{"speech": "Fox."}]}
            with self.assertRaisesRegex(ValueError, "requires_exact_background"):
                attach_reviewed_art(story, environ={
                    "ASTRA_PRELOAD_REVIEWED_CHARACTER_MANIFEST": str(char_manifest)})

    def test_matching_character_and_background_manifests_attach_together(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bg_manifest, char_manifest = self._assets(root)
            story = {"content_id": "test", "story_beats": [{"speech": "Fox."}]}
            result = attach_reviewed_art(story, environ={
                "ASTRA_PRELOAD_REVIEWED_ART_MANIFEST": str(bg_manifest),
                "ASTRA_PRELOAD_REVIEWED_CHARACTER_MANIFEST": str(char_manifest)})
            self.assertEqual(result["reviewed_art_manifest"], str(bg_manifest))
            self.assertEqual(result["reviewed_character_art_manifest"], str(char_manifest))

    def test_missing_manifest_fails_closed(self):
        with self.assertRaises(FileNotFoundError):
            attach_reviewed_art({"content_id": "test", "story_beats": [{"speech": "Fox."}]},
                                environ={"ASTRA_PRELOAD_REVIEWED_ART_MANIFEST": "/missing/approved-art.json"})


if __name__ == "__main__":
    unittest.main()
