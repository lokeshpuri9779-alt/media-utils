import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tools.astra_promote_episode_approved_cinematic_assets import preserve_approved_references


class ApprovedCinematicReferenceTests(unittest.TestCase):
    def fixture(self, root):
        intake = root / "intake"
        source_root = intake / "wikimedia-intake"
        source_root.mkdir(parents=True)
        buffer = io.BytesIO()
        Image.new("RGB", (320, 568), (40, 60, 90)).save(buffer, format="PNG")
        data = buffer.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        relative = "art/shorts/backgrounds/observatory-demo.png"
        source_file = source_root / relative
        source_file.parent.mkdir(parents=True)
        source_file.write_bytes(data)
        asset = {
            "id": "observatory-demo", "scene": "observatory",
            "sha256": digest, "path": relative, "license": "CC-BY-SA-4.0",
            "source": "https://upload.wikimedia.org/demo.png",
            "source_page": "https://commons.wikimedia.org/wiki/File:Demo.jpg",
            "license_url": "https://creativecommons.org/licenses/by-sa/4.0",
            "artist": "Demo Creator", "attribution": "Demo Creator",
            "kind": "background", "format": "shorts", "tags": ["observatory"],
            "style": "cinematic-photoreal"
        }
        intake_manifest = source_root / "art/cinematic-background-intake.json"
        intake_manifest.parent.mkdir(parents=True, exist_ok=True)
        intake_manifest.write_text(json.dumps({
            "schema": "astra.cinematic-background-intake.v1",
            "assets": [asset]
        }), encoding="utf-8")
        approval = root / "approval.json"
        approval.write_text(json.dumps({
            "schema": "astra.episode-scoped-cinematic-approval.v1",
            "safeguards": {"hash_bound": True, "license_provenance_preserved": True},
            "episodes": [{"episode_id": "rayvan-season-01-episode-02",
                          "assets": ["observatory-demo"]}],
            "decisions": [{**{key: asset[key] for key in
                             ("id", "scene", "sha256", "license", "source_page",
                              "license_url", "artist", "attribution", "path")},
                           "asset_id": "observatory-demo", "decision": "approve"}]
        }), encoding="utf-8")
        pack = root / "pack"
        (pack / "art").mkdir(parents=True)
        (pack / "art/manifest.json").write_text(
            json.dumps({"assets": []}), encoding="utf-8"
        )
        return intake, pack, approval, digest, data

    def test_approved_photo_is_preserved_as_source_only_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            intake, pack, approval, digest, data = self.fixture(Path(tmp))
            result = preserve_approved_references(
                intake, pack, approval, "rayvan-season-01-episode-02"
            )
            manifest = json.loads((pack / "art/manifest.json").read_text())
            reference = result["approved_references"][0]
            entry = manifest["assets"][0]
            self.assertEqual(result["approved_reference_count"], 1)
            self.assertEqual(result["production_asset_count"], 0)
            self.assertFalse(reference["production_selected"])
            self.assertIn("CC-BY-SA-4.0", reference["credit_line"])
            self.assertEqual(reference["license_url"],
                             "https://creativecommons.org/licenses/by-sa/4.0")
            self.assertEqual(entry["status"], "source_only")
            self.assertEqual(entry["sha256"], digest)
            self.assertEqual((pack / reference["path"]).read_bytes(), data)
            self.assertFalse(result["render_authorized"])
            self.assertFalse(result["publication_authorized"])
            self.assertFalse(result["original_source_pack_modified"])

    def test_rejects_source_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            intake, pack, approval, _, _ = self.fixture(Path(tmp))
            source = intake / "wikimedia-intake/art/shorts/backgrounds/observatory-demo.png"
            source.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "source_asset_hash_mismatch"):
                preserve_approved_references(
                    intake, pack, approval, "rayvan-season-01-episode-02"
                )

    def test_rejects_episode_outside_explicit_approval_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            intake, pack, approval, _, _ = self.fixture(Path(tmp))
            with self.assertRaisesRegex(ValueError, "episode_not_in_approved_scope"):
                preserve_approved_references(
                    intake, pack, approval, "rayvan-season-01-episode-04"
                )


if __name__ == "__main__":
    unittest.main()
