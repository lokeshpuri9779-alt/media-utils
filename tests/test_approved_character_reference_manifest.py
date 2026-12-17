import json
import tempfile
import unittest
from pathlib import Path

from astra_v2.series_character_approval import (\n    approved_character_reference_manifest, approved_wardrobe_reference_manifest,\n)


class ApprovedCharacterReferenceManifestTests(unittest.TestCase):
    def setUp(self):
        self.story = {
            "series_id": "series-1",
            "content_id": "rayvan-season-01-episode-01",
            "protagonist_name": "Mara",
        }
        self.registry = {
            "version": 1,
            "characters": {
                "series-1": {
                    "approved": True,
                    "character_id": "mara",
                    "character_name": "Mara",
                    "character_bible_id": "mara-v1",
                    "wardrobe_id": "mara-teal-v1",
                    "reference_artwork": {
                        "mara-v1": {"path": "approved/mara.png", "sha256": "a" * 64},
                        "unapproved-character": {
                            "path": "unapproved.png", "sha256": "b" * 64
                        },
                    },
                }
            },
        }

    def test_only_exact_approved_character_reference_is_exposed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "registry.json"
            path.write_text(json.dumps(self.registry), encoding="utf-8")
            self.assertEqual(
                approved_character_reference_manifest(self.story, path),
                {"mara-v1": {"path": "approved/mara.png", "sha256": "a" * 64}},
            )

    def test_only_exact_approved_wardrobe_reference_is_exposed(self):
        self.registry["characters"]["series-1"]["wardrobe_reference_artwork"] = {
            "mara-teal-v1": {"path": "approved/teal-jacket.png", "sha256": "c" * 64},
            "unapproved-wardrobe": {"path": "other.png", "sha256": "d" * 64},
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "registry.json"
            path.write_text(json.dumps(self.registry), encoding="utf-8")
            self.assertEqual(
                approved_wardrobe_reference_manifest(self.story, path),
                {"mara-teal-v1": {"path": "approved/teal-jacket.png", "sha256": "c" * 64}},
            )

    def test_malformed_approved_wardrobe_reference_fails_closed(self):
        self.registry["characters"]["series-1"]["wardrobe_reference_artwork"] = {
            "mara-teal-v1": {"path": "../outside.png", "sha256": "bad"}
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "registry.json"
            path.write_text(json.dumps(self.registry), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid approved wardrobe reference"):
                approved_wardrobe_reference_manifest(self.story, path)

    def test_unapproved_series_does_not_expose_reference_art(self):
        self.registry["characters"]["series-1"]["approved"] = False
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "registry.json"
            path.write_text(json.dumps(self.registry), encoding="utf-8")
            self.assertIsNone(approved_character_reference_manifest(self.story, path))

    def test_malformed_approved_reference_fails_closed(self):
        self.registry["characters"]["series-1"]["reference_artwork"]["mara-v1"] = {
            "path": "../outside.png", "sha256": "not-a-hash"
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "registry.json"
            path.write_text(json.dumps(self.registry), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid approved reference artwork"):
                approved_character_reference_manifest(self.story, path)


if __name__ == "__main__":
    unittest.main()

