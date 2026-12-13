import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from astra_v2.warehouse_qa_evidence import (
    qa_evidence_digest, verify_qa_claim, sign_qa_registry, verify_signed_qa_registry,
)


class QaEvidenceTests(unittest.TestCase):
    def test_attestation_bound_to_video_approval_and_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "video.mp4"
            video.write_bytes(b"video-for-digest-binding")
            import hashlib
            digest = hashlib.sha256(video.read_bytes()).hexdigest()
            approval = "a" * 64
            record = {"schema": "astra.av.qa.v1", "content_id": "short-1",
                      "decision": "approve", "reviewer": "independent-reviewer",
                      "review_notes": "Audio and visuals reviewed",
                      "video_sha256": digest, "approval_digest": approval}
            registry = root / "qa.json"
            registry.write_text(json.dumps({"schema": "astra.qa.registry.v1", "reviews": [record]}))
            claim = {"content_id": "short-1", "approval_digest": approval,
                     "qa_digest": qa_evidence_digest(record)}
            candidate = {"content_id": "short-1", "format": "short", "sha256": digest}
            with patch("astra_v2.creative.inspect_video") as inspector:
                self.assertTrue(verify_qa_claim(claim, candidate, video, registry))
                inspector.assert_called_once()
                bad = dict(claim, qa_digest="0" * 64)
                with self.assertRaisesRegex(ValueError, "qa_attestation_digest_mismatch"):
                    verify_qa_claim(bad, candidate, video, registry)
                altered = dict(record, review_notes="Altered")
                registry.write_text(json.dumps({"schema": "astra.qa.registry.v1", "reviews": [altered]}))
                with self.assertRaisesRegex(ValueError, "qa_attestation_digest_mismatch"):
                    verify_qa_claim(claim, candidate, video, registry)
                registry.write_text(json.dumps({"schema": "astra.qa.registry.v1", "reviews": [record]}))
                video.write_bytes(b"modified-video")
                with self.assertRaisesRegex(ValueError, "qa_evidence_package_mismatch"):
                    verify_qa_claim(claim, candidate, video, registry)


    def test_signed_registry_requires_trusted_ed25519_signature(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            private = Ed25519PrivateKey.generate()
            private_path = root / "qa-private.pem"
            private_path.write_bytes(private.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ))
            private_path.chmod(0o600)
            public_b64 = base64.b64encode(private.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw
            )).decode("ascii")
            record = {"schema": "astra.qa.registry.v1", "reviews": [{
                "schema": "astra.av.qa.v1", "content_id": "short-1",
                "decision": "approve", "reviewer": "qa-reviewer",
                "review_notes": "Full audiovisual review complete",
            }]}
            envelope = sign_qa_registry(record, private_path, public_b64)
            signed_path = root / "qa-signed.json"
            signed_path.write_text(json.dumps(envelope))
            self.assertEqual(verify_signed_qa_registry(signed_path, public_b64), record)
            altered = dict(envelope)
            altered["record"] = dict(record, reviews=[])
            signed_path.write_text(json.dumps(altered))
            with self.assertRaisesRegex(ValueError, "signed_qa_registry_signature_invalid"):
                verify_signed_qa_registry(signed_path, public_b64)
            with self.assertRaisesRegex(ValueError, "qa_signing_key_does_not_match_trusted_public_key"):
                sign_qa_registry(record, private_path, base64.b64encode(b"z" * 32).decode("ascii"))


if __name__ == "__main__":
    unittest.main()
