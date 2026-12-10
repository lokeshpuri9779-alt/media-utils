"""Exact background-pair binding for reviewed transparent character sprites."""
import hashlib
import hmac
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from PIL import Image, ImageDraw
from astra_v2.story_art_direction import (
    bind_reviewed_scenes, bind_reviewed_character_scenes,
)
from astra_v2.reviewed_character_compositor import draw_reviewed_character_overlay
from astra.asset_library import load_assets


class ReviewedCharacterSceneBindingTests(unittest.TestCase):
    def _manifests(self, root):
        folder = root / "art" / "assets" / "reviewed"
        folder.mkdir(parents=True)
        bg_path = folder / "background.png"
        Image.new("RGB", (540, 960), (10, 20, 30)).save(bg_path)
        char_path = folder / "character.png"
        character = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        ImageDraw.Draw(character).ellipse((80, 50, 430, 460), fill=(120, 150, 50, 255))
        character.save(char_path)
        bg_row = {
            "id": "background-001", "status": "approved", "category": "background",
            "story_content_id": "fox-story", "scene_id": "001",
            "sha256": hashlib.sha256(bg_path.read_bytes()).hexdigest(),
            "path": "art/assets/reviewed/background.png", "tags": [],
        }
        char_row = {
            "id": "character-001", "status": "approved", "category": "character",
            "story_content_id": "fox-story", "scene_id": "001",
            "sha256": hashlib.sha256(char_path.read_bytes()).hexdigest(),
            "path": "art/assets/reviewed/character.png", "tags": ["fox"],
            "background_plate_character_free": True,
            "background_artwork_asset_id": bg_row["id"],
            "background_sha256": bg_row["sha256"],
        }
        bg_manifest = root / "art" / "background-manifest.json"
        char_manifest = root / "art" / "character-manifest.json"
        bg_manifest.write_text(json.dumps({"assets": [bg_row]}), encoding="utf-8")
        char_manifest.write_text(json.dumps({"assets": [char_row]}), encoding="utf-8")
        return bg_manifest, char_manifest, bg_row, char_row

    def _bound(self, root):
        bg_manifest, char_manifest, bg_row, char_row = self._manifests(root)
        plan = bind_reviewed_scenes(
            [{"speech": "The fox waits."}], "fox-story", bg_manifest)
        bound = bind_reviewed_character_scenes(plan, "fox-story", char_manifest)
        return bound, bg_manifest, char_manifest, bg_row, char_row

    def test_binds_exact_matching_background_pair_and_composites(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bound, bg_manifest, char_manifest, bg_row, char_row = self._bound(root)
            shot = bound[0]
            self.assertEqual(shot["character_artwork_asset_id"], "character-001")
            self.assertEqual(shot["character_background_artwork_asset_id"], "background-001")
            frame = Image.new("RGB", (1080, 1920), (10, 20, 30))
            self.assertIs(draw_reviewed_character_overlay(frame, shot), frame)
            self.assertNotEqual(frame.getpixel((540, 960)), (10, 20, 30))
            self.assertEqual(frame.getpixel((20, 20)), (10, 20, 30))

    def test_rejects_character_free_flag_without_exact_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bg_manifest, char_manifest, bg_row, char_row = self._manifests(root)
            data = json.loads(char_manifest.read_text())
            data["assets"][0].pop("background_artwork_asset_id")
            data["assets"][0].pop("background_sha256")
            char_manifest.write_text(json.dumps(data))
            plan = bind_reviewed_scenes([{"speech": "Fox."}], "fox-story", bg_manifest)
            with self.assertRaisesRegex(ValueError, "character/background approval pair"):
                bind_reviewed_character_scenes(plan, "fox-story", char_manifest)

    def test_rejects_swapped_background_id_and_wrong_story_or_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bg_manifest, char_manifest, bg_row, char_row = self._manifests(root)
            data = json.loads(char_manifest.read_text())
            data["assets"][0]["background_artwork_asset_id"] = "swapped-background"
            char_manifest.write_text(json.dumps(data))
            plan = bind_reviewed_scenes([{"speech": "Fox."}], "fox-story", bg_manifest)
            with self.assertRaises(ValueError):
                bind_reviewed_character_scenes(plan, "fox-story", char_manifest)
            data["assets"][0]["background_artwork_asset_id"] = bg_row["id"]
            data["assets"][0]["story_content_id"] = "other-story"
            char_manifest.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                bind_reviewed_character_scenes(plan, "fox-story", char_manifest)
            data["assets"][0]["story_content_id"] = "fox-story"
            data["assets"][0]["scene_id"] = "002"
            char_manifest.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                bind_reviewed_character_scenes(plan, "fox-story", char_manifest)

    def test_rejects_changed_background_bytes_at_binding_and_composite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bound, bg_manifest, char_manifest, bg_row, char_row = self._bound(root)
            bg_path = root / "art" / "assets" / "reviewed" / "background.png"
            Image.new("RGB", (540, 960), (200, 20, 20)).save(bg_path)
            with self.assertRaises(ValueError):
                bind_reviewed_character_scenes(
                    bind_reviewed_scenes([{"speech": "Fox."}], "fox-story", bg_manifest),
                    "fox-story", char_manifest)
            # Even a previously bound shot must fail if the plate changes before compositing.
            frame = Image.new("RGB", (1080, 1920), (10, 20, 30))
            with self.assertRaisesRegex(ValueError, "background_digest_mismatch"):
                draw_reviewed_character_overlay(frame, bound[0])

    def test_character_background_pair_is_covered_by_hmac_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bg_manifest, char_manifest, bg_row, char_row = self._manifests(root)
            key = "test-review-signing-key-at-least-32-chars"
            decision = {
                "approved": True,
                "sha256": char_row["sha256"],
                "semantic_match": True,
                "character_continuity": True,
            }
            row = json.loads(char_manifest.read_text())["assets"][0]
            row.update({
                "source": "omniroute",
                "review_status": "approved",
                "review_decision": decision,
            })
            signed = {
                "asset_id": row["id"],
                "sha256": row["sha256"],
                "story_content_id": row["story_content_id"],
                "scene_id": row["scene_id"],
                "decision": decision,
                "background_artwork_asset_id": row["background_artwork_asset_id"],
                "background_sha256": row["background_sha256"],
                "background_plate_character_free": True,
            }
            row["review_receipt_sha256"] = hmac.new(
                key.encode(),
                json.dumps(signed, sort_keys=True, separators=(",", ":")).encode(),
                hashlib.sha256,
            ).hexdigest()
            char_manifest.write_text(json.dumps({"assets": [row]}))
            with patch.dict(os.environ, {"ASTRA_ART_REVIEW_HMAC_KEY": key}):
                self.assertEqual(len(load_assets(char_manifest)), 1)
                tampered = json.loads(char_manifest.read_text())
                tampered["assets"][0]["background_artwork_asset_id"] = "swapped-plate"
                char_manifest.write_text(json.dumps(tampered))
                self.assertEqual(load_assets(char_manifest), [])
                tampered["assets"][0]["background_artwork_asset_id"] = bg_row["id"]
                tampered["assets"][0]["background_plate_character_free"] = False
                char_manifest.write_text(json.dumps(tampered))
                self.assertEqual(load_assets(char_manifest), [])

    def test_rejects_duplicate_background_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bg_manifest, char_manifest, bg_row, char_row = self._manifests(root)
            data = json.loads(bg_manifest.read_text())
            duplicate = dict(data["assets"][0])
            duplicate["id"] = "background-duplicate"
            data["assets"].append(duplicate)
            bg_manifest.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                bind_reviewed_scenes([{"speech": "Fox."}], "fox-story", bg_manifest)


if __name__ == "__main__":
    unittest.main()
