import io
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

from tools.astra_restore_visual_pack import restore


class RestoreVisualPackTests(unittest.TestCase):
    def make_archive(self, root, license_name="original"):
        image_buffer = io.BytesIO()
        Image.new("RGB", (96, 160), (20, 40, 60)).save(image_buffer, format="PNG")
        manifest = {
            "assets": [{
                "id": "shorts-observatory-0000",
                "path": "art/shorts/backgrounds/observatory-0000.png",
                "kind": "background",
                "license": license_name,
                "source": "ASTRA visual_artifact_library procedural generator",
                "artist": "ASTRA original procedural generator",
                "style": "stylized-illustration",
                "tags": ["observatory", "background", "shorts", "environment"],
                "sha256": __import__("hashlib").sha256(image_buffer.getvalue()).hexdigest(),
            }]
        }
        archive = root / "pack.zip"
        with ZipFile(archive, "w") as zipped:
            zipped.writestr("art/manifest.json", json.dumps(manifest))
            zipped.writestr("art/shorts/backgrounds/observatory-0000.png",
                            image_buffer.getvalue())
        return archive

    def test_trusted_original_assets_are_migrated_to_approved_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = self.make_archive(root)
            destination = root / "restored"
            report = restore(archive, destination, expected=1)
            manifest = json.loads((destination / "art/manifest.json").read_text())
            self.assertEqual(report["verified_files"], 1)
            self.assertEqual(manifest["assets"][0]["status"], "approved")

    def test_external_license_is_not_auto_approved_as_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = self.make_archive(root, license_name="CC0-1.0")
            with self.assertRaisesRegex(ValueError, "legacy_asset_provenance_not_trusted"):
                restore(archive, root / "restored", expected=1)


if __name__ == "__main__":
    unittest.main()
