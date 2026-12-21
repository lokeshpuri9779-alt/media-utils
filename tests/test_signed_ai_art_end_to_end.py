"""End-to-end signed AI scene artwork export, binding and rendering checks."""
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from cryptography.hazmat.primitives import serialization

from astra_v2.omniroute_image_assets import preproduce, export_reviewed_render_manifest
from astra_v2.artwork_review_signoff import sign_artwork_review
from astra_v2.export_signed_artwork import export_signed_artwork
from astra_v2.story_art_direction import bind_reviewed_scenes
from astra.asset_library import draw_asset_for_scene, load_assets
from artwork_review_test_utils import reviewer_keypair, signed_review


def image_bytes():
    image = Image.new("RGB", (540, 960), (90, 140, 180))
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


class SignedArtEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.private_key, self.public_key = reviewer_keypair()
        self.key_patch = patch.dict(os.environ, {"ASTRA_ART_REVIEW_PUBLIC_KEY": self.public_key})
        self.key_patch.start()
        self.addCleanup(self.key_patch.stop)
    def test_approved_ai_image_exports_binds_and_renders_with_valid_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            story = {"content_id": "signed-fox",
                "visual_bible": {"characters": {"fox": "red fox"},
                                 "objects": {"bell": "small brass bell"},
                                 "locations": {"woodland": "quiet woodland clearing"}},
                "story_beats": [{"speech": "The fox finds a bell.",
                                 "visual_prompt": "A red fox discovers a small brass bell in a quiet woodland clearing."}]}
            queue = {"rewrites": [{"status": "awaiting_independent_editorial_approval",
                                    "story": story}]}
            with patch("astra_v2.omniroute_image_assets.image_quality_report",
                       return_value={"passed": True}):
                produced = preproduce(queue, root, generator=lambda prompt: image_bytes())
                asset = produced["assets"][0]
                preproduction_path = root / "preproduction.json"
                preproduction_path.write_text(json.dumps(produced))
                private_path = root / "reviewer.pem"
                private_path.write_bytes(self.private_key.private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption()))
                private_path.chmod(0o600)
                public_path = root / "reviewer.pub"
                public_path.write_text(self.public_key)
                reviews_dir = root / "signed-reviews"
                receipt_path = reviews_dir / (asset["request_sha256"] + ".json")
                reviews_dir.mkdir()
                sign_artwork_review(
                    preproduction_path=preproduction_path, root=root,
                    request_sha256=asset["request_sha256"],
                    private_key_path=private_path, trusted_public_key_path=public_path,
                    reviewer_id="reviewer-01", output_path=receipt_path,
                    confirm_visual_review=True, semantic_match=True,
                    character_continuity=True)
                manifest = root / "art" / "manifest.json"
                result = export_signed_artwork(
                    preproduction_path=preproduction_path, root=root,
                    reviews_dir=reviews_dir, manifest_path=manifest)
                self.assertEqual(result["assets"], 1)
                plan = bind_reviewed_scenes(
                    [{"speech": "The fox finds a bell."}], "signed-fox", manifest)
                frame = Image.new("RGB", (540, 960), (0, 0, 0))
                self.assertTrue(draw_asset_for_scene(frame, plan[0], manifest_path=manifest))
                self.assertEqual(frame.getpixel((270, 480)), (90, 140, 180))
                record = json.loads(manifest.read_text())["assets"][0]
                record["review_record"]["character_continuity"] = False
                manifest.write_text(json.dumps({"assets": [record]}))
                self.assertEqual(load_assets(manifest), [])
                with self.assertRaises(ValueError):
                    bind_reviewed_scenes(plan, "signed-fox", manifest)

    def test_unsigned_or_wrong_key_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            story = {"content_id": "fox",
                     "visual_bible": {"characters": {"fox": "red fox"},
                                      "objects": {"bell": "small brass bell"},
                                      "locations": {"woodland": "quiet woodland clearing"}},
                     "story_beats": [{"speech": "The bell rings.",
                                      "visual_prompt": "A red fox rings a small brass bell in a quiet woodland clearing."}]}
            queue = {"rewrites": [{"status": "awaiting_independent_editorial_approval",
                                    "story": story}]}
            with patch("astra_v2.omniroute_image_assets.image_quality_report",
                       return_value={"passed": True}):
                produced = preproduce(queue, root, generator=lambda prompt: image_bytes())
                asset = produced["assets"][0]
                decisions = {asset["request_sha256"]: signed_review(asset, self.private_key)}
                manifest = root / "art" / "manifest.json"
                with patch.dict(os.environ, {"ASTRA_ART_REVIEW_PUBLIC_KEY": ""}):
                    with self.assertRaisesRegex(ValueError, "public key"):
                        export_reviewed_render_manifest(produced, root, decisions, manifest)
                export_reviewed_render_manifest(produced, root, decisions, manifest)
                _, wrong_public_key = reviewer_keypair()
                with patch.dict(os.environ, {"ASTRA_ART_REVIEW_PUBLIC_KEY": wrong_public_key}):
                    self.assertEqual(load_assets(manifest), [])


if __name__ == "__main__":
    unittest.main()
