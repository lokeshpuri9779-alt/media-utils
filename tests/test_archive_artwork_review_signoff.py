import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PIL import Image

from astra_v2.archive_artwork_review_signoff import sign_archive_artwork_review
from astra_v2.artwork_review_contract import archive_artwork_request_sha256, trusted_public_key, verify_artwork_review


class ArchiveArtworkSignoffTests(unittest.TestCase):
    def test_signs_one_exact_archive_asset_and_appends_decision(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            image = root / "scene.png"
            Image.new("RGB", (540, 960), (40, 80, 120)).save(image, format="PNG")
            digest = hashlib.sha256(image.read_bytes()).hexdigest()
            row = {"id": "scene-001", "status": "pending_review", "source_status": "review_only", "category": "background",
                   "story_content_id": "story-a", "scene_id": "001",
                   "artifact": {"sha256": digest, "uri": "s3://bucket/scene-001.png"}}
            receipt = root / "receipt.json"
            receipt.write_text(json.dumps({"schema": "astra.artwork.archive.v1",
                                           "approved": 0, "assets": [row]}))
            private = Ed25519PrivateKey.generate()
            private_path = root / "reviewer.pem"
            private_path.write_bytes(private.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption()))
            private_path.chmod(0o600)
            public = base64.b64encode(private.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode("ascii")
            public_path = root / "reviewer.pub"
            public_path.write_text(public)
            decisions = root / "decisions.json"
            kwargs = dict(receipt_path=receipt, asset_id="scene-001", image_path=image,
                          private_key_path=private_path, trusted_public_key_path=public_path,
                          reviewer_id="reviewer-01", decisions_path=decisions)
            with self.assertRaisesRegex(ValueError, "confirmation"):
                sign_archive_artwork_review(**kwargs)
            result = sign_archive_artwork_review(
                **kwargs, confirm_visual_review=True, semantic_match=True,
                character_continuity=True)
            self.assertFalse(result["production_approved"])
            document = json.loads(decisions.read_text())["scene-001"]
            self.assertEqual(archive_artwork_request_sha256(row),
                             document["record"]["request_sha256"])
            verify_artwork_review(document, public_key_b64=public,
                expected={"request_sha256": archive_artwork_request_sha256(row),
                          "asset_sha256": digest, "story_content_id": "story-a", "scene_id": "001"})
            with self.assertRaisesRegex(ValueError, "already_exists"):
                sign_archive_artwork_review(
                    **kwargs, confirm_visual_review=True, semantic_match=True,
                    character_continuity=True)

    def test_refuses_image_not_matching_remote_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            image = root / "scene.png"
            Image.new("RGB", (540, 960), (40, 80, 120)).save(image, format="PNG")
            digest = "a" * 64
            row = {"id": "scene-001", "status": "pending_review", "category": "background",
                   "story_content_id": "story-a", "scene_id": "001",
                   "artifact": {"sha256": digest, "uri": "s3://bucket/scene-001.png"}}
            receipt = root / "receipt.json"
            receipt.write_text(json.dumps({"schema": "astra.artwork.archive.v1",
                                           "approved": 0, "assets": [row]}))
            with self.assertRaisesRegex(ValueError, "does_not_match"):
                sign_archive_artwork_review(receipt_path=receipt, asset_id="scene-001",
                    image_path=image, private_key_path=root / "missing.pem",
                    trusted_public_key_path=root / "missing.pub", reviewer_id="reviewer-01",
                    decisions_path=root / "decisions.json", confirm_visual_review=True,
                    semantic_match=True, character_continuity=True)


if __name__ == "__main__":
    unittest.main()
