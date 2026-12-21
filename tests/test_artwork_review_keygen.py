import base64
import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.artwork_review_keygen import generate_keypair


class ArtworkReviewKeygenTests(unittest.TestCase):
    def test_generates_private_only_key_and_public_verification_key(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            private_path = root / "private" / "reviewer.pem"
            public_path = root / "public" / "reviewer.b64"
            result = generate_keypair(private_path, public_path)
            self.assertEqual(result["private_key_mode"], "0600")
            self.assertFalse(result["private_key_printed"])
            private = serialization.load_pem_private_key(private_path.read_bytes(), password=None)
            self.assertIsInstance(private, Ed25519PrivateKey)
            derived = private.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            self.assertEqual(base64.b64decode(public_path.read_text().strip()), derived)
            if __import__("os").name == "posix":
                self.assertEqual(private_path.stat().st_mode & 0o777, 0o600)
            with self.assertRaisesRegex(FileExistsError, "refusing_to_overwrite"):
                generate_keypair(private_path, public_path)

    def test_rejects_same_path_for_private_and_public_keys(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "same.key"
            with self.assertRaisesRegex(ValueError, "paths_must_differ"):
                generate_keypair(path, path)


if __name__ == "__main__":
    unittest.main()
