import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw
from cryptography.hazmat.primitives import serialization

from astra.asset_library import draw_asset_for_scene, load_assets
from astra_v2.artwork_gap_preproduction import preproduce_gap_packet
from astra_v2.artwork_review_signoff import sign_artwork_review
from astra_v2.omniroute_image_assets import export_reviewed_render_manifest
from artwork_review_test_utils import reviewer_keypair


def review_packet():
    return {
        "schema_version": 1,
        "kind": "astra_independent_scene_artwork_review_packet",
        "semantic_quality": "not_verified",
        "automatic_image_generation": False,
        "automatic_approval": False,
        "publication_approval": False,
        "publication_triggered": False,
        "tasks": [{
            "content_id": "story-1", "scene_id": "scene-001",
            "illustration_request": {
                "status": "prepared_not_submitted", "story_content_id": "story-1",
                "review_scene_id": "scene-001", "source_scene_ordinal": "002",
                "story_visual_sha256": "a" * 64,
                "prompt": "A red fox discovers a brass key in an old clock room.",
                "continuity_status": "not_verified",
                "provider_submitted": False, "asset_generated": False,
            },
        }],
    }


def png_bytes():
    image = Image.new("RGB", (576, 1024), (20, 40, 60))
    draw = ImageDraw.Draw(image)
    draw.ellipse((120, 160, 456, 800), fill=(180, 80, 40))
    draw.rectangle((240, 380, 336, 680), fill=(220, 190, 60))
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


class GapPreproductionSignedReviewTests(unittest.TestCase):
    def test_real_gap_output_signs_exports_and_renders_exact_scene(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            produced = preproduce_gap_packet(
                review_packet(), root, execute=True,
                generator=lambda prompt: png_bytes())
            row = produced["assets"][0]
            self.assertEqual(row["status"], "review_only")
            self.assertEqual(row["story_content_id"], "story-1")
            self.assertEqual(row["scene_id"], "scene-001")
            self.assertFalse(row["approved"])
            preproduction_path = root / "preproduction.json"
            preproduction_path.write_text(json.dumps(produced))

            private, public = reviewer_keypair()
            private_path = root / "reviewer.pem"
            private_path.write_bytes(private.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption()))
            private_path.chmod(0o600)
            public_path = root / "reviewer.pub"
            public_path.write_text(public)
            receipt_path = root / "signed-review.json"
            with patch.dict("os.environ", {"ASTRA_ART_REVIEW_PUBLIC_KEY": public}):
                result = sign_artwork_review(
                    preproduction_path=preproduction_path, root=root,
                    request_sha256=row["request_sha256"],
                    private_key_path=private_path, trusted_public_key_path=public_path,
                    reviewer_id="reviewer-01", output_path=receipt_path,
                    confirm_visual_review=True, semantic_match=True,
                    character_continuity=True)
                document = json.loads(receipt_path.read_text())
                manifest = root / "art" / "manifest.json"
                exported = export_reviewed_render_manifest(
                    produced, root, {row["request_sha256"]: document}, manifest)
                assets = load_assets(manifest)
                self.assertEqual(exported["assets"], 1)
                self.assertEqual(len(assets), 1)
                self.assertFalse(result["production_approved"])
                scene = {"artwork_asset_id": assets[0]["id"],
                         "story_content_id": "story-1", "scene_id": "scene-001"}
                frame = Image.new("RGB", (540, 960), (0, 0, 0))
                self.assertTrue(draw_asset_for_scene(frame, scene, manifest_path=manifest))
                self.assertEqual(frame.getpixel((270, 400)), (220, 190, 60))

                changed = json.loads(manifest.read_text())
                changed["assets"][0]["review_signature_ed25519"] = "A" * 88
                manifest.write_text(json.dumps(changed))
                self.assertEqual(load_assets(manifest), [])
                self.assertFalse(draw_asset_for_scene(
                    Image.new("RGB", (540, 960)), scene, manifest_path=manifest))


if __name__ == "__main__":
    unittest.main()
