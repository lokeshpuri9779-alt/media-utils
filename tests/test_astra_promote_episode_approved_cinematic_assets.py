import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tools.astra_promote_episode_approved_cinematic_assets import (
    create_approved_observatory_crop_variant, create_stylized_cinematic_derivative,
    promote_episode_assets,
)


class EpisodeAssetPromotionTests(unittest.TestCase):
    def fixture(self, root):
        intake = root / "intake"
        source_root = intake / "wikimedia-intake"
        source_root.mkdir(parents=True)
        buffer = io.BytesIO()
        Image.new("RGB", (320, 568), (40, 60, 90)).save(buffer, format="PNG")
        data = buffer.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        relative = "art/shorts/backgrounds/observatory-demo.png"
        (source_root / relative).parent.mkdir(parents=True)
        (source_root / relative).write_bytes(data)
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
        (source_root / "art/cinematic-background-intake.json").parent.mkdir(parents=True, exist_ok=True)
        (source_root / "art/cinematic-background-intake.json").write_text(
            json.dumps({"schema": "astra.cinematic-background-intake-manifest.v1",
                        "assets": [asset]}), encoding="utf-8")
        approval = root / "approval.json"
        approval.write_text(json.dumps({
            "schema": "astra.episode-scoped-cinematic-approval.v1",
            "safeguards": {"hash_bound": True, "license_provenance_preserved": True},
            "episodes": [{"episode_id": "rayvan-season-01-episode-02",
                          "assets": ["observatory-demo"]}],
            "decisions": [{**{k: asset[k] for k in
                             ("id", "scene", "sha256", "license", "source_page",
                              "license_url", "artist", "attribution", "path")},
                           "asset_id": "observatory-demo", "decision": "approve"}]
        }), encoding="utf-8")
        pack = root / "pack"
        (pack / "art").mkdir(parents=True)
        (pack / "art/manifest.json").write_text(json.dumps({"assets": []}), encoding="utf-8")
        return intake, pack, approval, digest

    def test_promotes_only_episode_scoped_hash_verified_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            intake, pack, approval, digest = self.fixture(Path(tmp))
            result = promote_episode_assets(intake, pack, approval,
                                            "rayvan-season-01-episode-02")
            manifest = json.loads((pack / "art/manifest.json").read_text())
            self.assertEqual(result["promoted_asset_count"], 1)
            self.assertEqual(result["assets"][0]["artist"], "Demo Creator")
            self.assertIn("CC-BY-SA-4.0", result["assets"][0]["credit_line"])
            self.assertEqual(result["assets"][0]["license_url"],
                             "https://creativecommons.org/licenses/by-sa/4.0")
            self.assertFalse(result["render_authorized"])
            self.assertFalse(result["publication_authorized"])
            self.assertFalse(result["source_pack_modified"])
            source_entry = next(item for item in manifest["assets"]
                                if item["id"] == "observatory-demo")
            derivative_entry = next(item for item in manifest["assets"]
                                    if item["id"] == result["assets"][0]["asset_id"])
            self.assertEqual(source_entry["status"], "source_only")
            self.assertEqual(source_entry["sha256"], digest)
            self.assertEqual(derivative_entry["status"], "approved")
            self.assertEqual(derivative_entry["license_url"],
                             "https://creativecommons.org/licenses/by-sa/4.0")
            self.assertEqual(derivative_entry["style"], "graphic-novel-illustration")
            self.assertEqual(
                (pack / "art/shorts/backgrounds/observatory-demo.png").read_bytes(),
                (intake / "wikimedia-intake/art/shorts/backgrounds/observatory-demo.png").read_bytes(),
            )

    def test_rejects_source_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            intake, pack, approval, _ = self.fixture(Path(tmp))
            source = intake / "wikimedia-intake/art/shorts/backgrounds/observatory-demo.png"
            source.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "source_asset_hash_mismatch"):
                promote_episode_assets(intake, pack, approval,
                                       "rayvan-season-01-episode-01")

    def test_stylized_and_crop_derivatives_keep_license_and_source_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            pack = Path(tmp) / "pack"
            source_path = pack / "art/shorts/backgrounds/source.png"
            source_path.parent.mkdir(parents=True)
            Image.new("RGB", (320, 568), (40, 60, 90)).save(source_path)
            source = {
                "id": "observatory-source", "path": "art/shorts/backgrounds/source.png",
                "sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
                "scene": "observatory", "tags": ["observatory"],
                "license": "CC-BY-SA-4.0",
                "source": "https://upload.wikimedia.org/demo.png",
                "source_page": "https://commons.wikimedia.org/wiki/File:Demo.jpg",
                "license_url": "https://creativecommons.org/licenses/by-sa/4.0",
                "artist": "Demo Creator", "attribution": "Demo Creator",
                "style": "cinematic-photoreal"
            }
            illustrated = create_stylized_cinematic_derivative(pack, source_path, source)
            self.assertEqual(illustrated["style"], "graphic-novel-illustration")
            self.assertEqual(illustrated["license"], source["license"])
            self.assertEqual(illustrated["source_page"], source["source_page"])
            self.assertEqual(illustrated["artist"], source["artist"])
            self.assertEqual(illustrated["derivative_of"], source["id"])
            self.assertEqual(illustrated["source_asset_sha256"], source["sha256"])
            self.assertEqual(illustrated["status"], "approved")

            variant = create_approved_observatory_crop_variant(
                pack, illustrated, "episode-three-a"
            )
            self.assertEqual(variant["license"], source["license"])
            self.assertEqual(variant["source_page"], source["source_page"])
            self.assertEqual(variant["artist"], source["artist"])
            self.assertEqual(variant["derivative_of"], illustrated["id"])
            self.assertEqual(variant["source_original_asset_id"], source["id"])
            self.assertEqual(variant["status"], "approved")
            self.assertEqual(len(variant["sha256"]), 64)
            with Image.open(pack / variant["path"]) as rendered:
                self.assertEqual(rendered.size, (320, 568))


    def test_rejects_episode_outside_explicit_approval_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            intake, pack, approval, _ = self.fixture(Path(tmp))
            with self.assertRaisesRegex(ValueError, "episode_not_in_approved_scope"):
                promote_episode_assets(intake, pack, approval,
                                       "rayvan-season-01-episode-04")


if __name__ == "__main__":
    unittest.main()
