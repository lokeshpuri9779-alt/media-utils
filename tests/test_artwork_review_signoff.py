import base64
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PIL import Image

from astra_v2.artwork_review_contract import trusted_public_key, verify_artwork_review
from astra_v2.artwork_review_signoff import sign_artwork_review


class ArtworkReviewSignoffTests(unittest.TestCase):
    def test_signer_requires_explicit_review_and_binds_exact_asset(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "sha256").mkdir()
            image_path = root / "scene.png"
            Image.new("RGB", (540, 960), (40, 80, 120)).save(image_path, format="PNG")
            digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
            request_id = hashlib.sha256(b"exact prompt and scene").hexdigest()
            packet = {"assets": [{
                "status": "review_only", "request_sha256": request_id,
                "sha256": digest, "path": "scene.png",
                "story_content_id": "story-1", "scene_id": "002",
            }]}
            packet_path = root / "preproduction.json"
            packet_path.write_text(json.dumps(packet))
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
            output = root / "reviews" / (request_id + ".json")
            kwargs = dict(preproduction_path=packet_path, root=root,
                          request_sha256=request_id, private_key_path=private_path,
                          trusted_public_key_path=public_path, reviewer_id="reviewer-01",
                          output_path=output)
            with self.assertRaisesRegex(ValueError, "confirmation"):
                sign_artwork_review(**kwargs)
            result = sign_artwork_review(**kwargs, confirm_visual_review=True,
                                         semantic_match=True, character_continuity=True)
            self.assertFalse(result["production_approved"])
            document = json.loads(output.read_text())
            record = verify_artwork_review(document, public_key_b64=public,
                expected={"request_sha256": request_id, "asset_sha256": digest,
                          "story_content_id": "story-1", "scene_id": "002"})
            self.assertEqual(record["reviewer_id"], "reviewer-01")
            with self.assertRaisesRegex(ValueError, "exact scene"):
                verify_artwork_review(document, public_key_b64=public,
                    expected={"request_sha256": request_id, "asset_sha256": digest,
                              "story_content_id": "story-1", "scene_id": "001"})
            with self.assertRaisesRegex(ValueError, "already exists"):
                sign_artwork_review(**kwargs, confirm_visual_review=True,
                                    semantic_match=True, character_continuity=True)

    def test_signer_rejects_missing_attestations_and_wrong_key(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            Image.new("RGB", (540, 960), (40, 80, 120)).save(root / "scene.png", format="PNG")
            digest = hashlib.sha256((root / "scene.png").read_bytes()).hexdigest()
            request_id = hashlib.sha256(b"prompt").hexdigest()
            packet_path = root / "packet.json"
            packet_path.write_text(json.dumps({"assets": [{
                "status": "review_only", "request_sha256": request_id,
                "sha256": digest, "path": "scene.png",
                "story_content_id": "story", "scene_id": "001"}]}))
            private = Ed25519PrivateKey.generate()
            private_path = root / "key.pem"
            private_path.write_bytes(private.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption()))
            private_path.chmod(0o600)
            other = Ed25519PrivateKey.generate()
            public_path = root / "wrong.pub"
            public_path.write_text(base64.b64encode(other.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode("ascii"))
            with self.assertRaisesRegex(ValueError, "attestations"):
                sign_artwork_review(preproduction_path=packet_path, root=root,
                    request_sha256=request_id, private_key_path=private_path,
                    trusted_public_key_path=public_path, reviewer_id="reviewer-01",
                    output_path=root / "receipt.json", confirm_visual_review=True,
                    semantic_match=True, character_continuity=False)
            with self.assertRaisesRegex(ValueError, "untrusted"):
                sign_artwork_review(preproduction_path=packet_path, root=root,
                    request_sha256=request_id, private_key_path=private_path,
                    trusted_public_key_path=public_path, reviewer_id="reviewer-01",
                    output_path=root / "receipt.json", confirm_visual_review=True,
                    semantic_match=True, character_continuity=True)


if __name__ == "__main__":
    unittest.main()
