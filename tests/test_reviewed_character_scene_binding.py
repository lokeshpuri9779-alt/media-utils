"""Exact-scene binding for independently approved transparent character sprites."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw
from astra_v2.story_art_direction import bind_reviewed_character_scenes
from astra_v2.reviewed_character_compositor import draw_reviewed_character_overlay


class ReviewedCharacterSceneBindingTests(unittest.TestCase):
    def _manifest(self, root, categories=("character", "character")):
        folder = root / "art" / "assets" / "reviewed"
        folder.mkdir(parents=True)
        rows = []
        for index, category in enumerate(categories, 1):
            path = folder / f"{index:03d}.png"
            image = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image)
            draw.ellipse((80, 50, 430, 460), fill=(120, 80 + index * 30, 50, 255))
            image.save(path, format="PNG")
            rows.append({
                "id": f"character-{index:03d}", "status": "approved",
                "category": category, "story_content_id": "fox-story",
                "scene_id": f"{index:03d}",
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "path": f"art/assets/reviewed/{index:03d}.png", "tags": ["fox"],
                "background_plate_character_free": True,
            })
        manifest = root / "art" / "manifest.json"
        manifest.write_text(json.dumps({"assets": rows}), encoding="utf-8")
        return manifest

    def test_binds_each_approved_character_sprite_to_its_exact_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self._manifest(root)
            original = [{"speech": "The fox looks left."},
                        {"speech": "The fox rings the bell."}]
            bound = bind_reviewed_character_scenes(original, "fox-story", manifest)
            self.assertEqual([row["character_artwork_asset_id"] for row in bound],
                             ["character-001", "character-002"])
            self.assertEqual([row["scene_id"] for row in bound], ["001", "002"])
            self.assertEqual(original[0], {"speech": "The fox looks left."})
            for row in bound:
                frame = Image.new("RGB", (1080, 1920), (10, 20, 30))
                self.assertIs(draw_reviewed_character_overlay(frame, row), frame)
                self.assertNotEqual(frame.getpixel((540, 960)), (10, 20, 30))
                self.assertEqual(frame.getpixel((20, 20)), (10, 20, 30))

    def test_rejects_wrong_story_missing_or_wrong_category_without_partial_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self._manifest(root, categories=("background", "character"))
            shots = [{"speech": "First."}, {"speech": "Second."}]
            with self.assertRaisesRegex(ValueError, "character sprite"):
                bind_reviewed_character_scenes(shots, "fox-story", manifest)
            with self.assertRaises(ValueError):
                bind_reviewed_character_scenes(shots, "other-story", manifest)
            self.assertEqual(shots, [{"speech": "First."}, {"speech": "Second."}])

    def test_rejects_fully_transparent_character_canvas(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self._manifest(root, categories=("character",))
            data = json.loads(manifest.read_text())
            path = root / data["assets"][0]["path"]
            Image.new("RGBA", (512, 512), (0, 0, 0, 0)).save(path, format="PNG")
            data["assets"][0]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(data))
            bound = bind_reviewed_character_scenes(
                [{"speech": "The fox waits."}], "fox-story", manifest
            )
            frame = Image.new("RGB", (1080, 1920), (10, 20, 30))
            with self.assertRaisesRegex(ValueError, "unavailable or invalid"):
                draw_reviewed_character_overlay(frame, bound[0])
            self.assertEqual(frame.getpixel((540, 960)), (10, 20, 30))


    def test_rejects_character_overlay_without_character_free_plate_attestation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self._manifest(root, categories=("character",))
            data = json.loads(manifest.read_text())
            data["assets"][0].pop("background_plate_character_free")
            manifest.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Missing or ambiguous approved character sprite"):
                bind_reviewed_character_scenes(
                    [{"speech": "The fox waits."}], "fox-story", manifest
                )

    def test_rejects_ambiguous_character_assets_for_a_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self._manifest(root, categories=("character",))
            data = json.loads(manifest.read_text())
            duplicate = dict(data["assets"][0])
            duplicate["id"] = "character-duplicate"
            data["assets"].append(duplicate)
            manifest.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                bind_reviewed_character_scenes(
                    [{"speech": "First."}], "fox-story", manifest)


if __name__ == "__main__":
    unittest.main()
