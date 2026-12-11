"""Regression tests for the authenticated caption review contract."""
import base64
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_handoff_contract import verify_review_bundle, _canonical


class CaptionHandoffContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.private = Ed25519PrivateKey.generate()
        self.public = base64.b64encode(self.private.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw)).decode()
        self.candidate = {
            "content_id": "rayvan-test-caption-001", "title": "Test caption short",
            "approved": False, "production_ready": False, "published": False,
        }
        self.video = b"v" * 4096
        (self.root / "rayvan-short.mp4").write_bytes(self.video)
        self._write_bundle()

    def tearDown(self):
        self.tmp.cleanup()

    def _json(self, name, value):
        (self.root / name).write_text(json.dumps(value), encoding="utf-8")

    def _write_bundle(self):
        candidate_hash = hashlib.sha256(_canonical(self.candidate)).hexdigest()
        video_hash = hashlib.sha256(self.video).hexdigest()
        self._json("candidate.json", self.candidate)
        caption_qa = {
            "status": "pass", "burned_in": True, "scene_count": 2,
            "covered_scenes": 2, "caption_phrases": 2,
            "covered_words": 4, "failures": [],
        }
        self._json("rayvan-short.captions.json", {
            "fps": 30, "duration_seconds": 55,
            "captions": [
                {"caption": "First phrase", "start": 0, "end": 2.5},
                {"caption": "Second phrase", "start": 2.5, "end": 5},
            ],
            "caption_qa": caption_qa,
        })
        captions_hash = hashlib.sha256((self.root / "rayvan-short.captions.json").read_bytes()).hexdigest()
        record = {
            "schema_version": 1, "candidate_id": self.candidate["content_id"],
            "candidate_sha256": candidate_hash, "video_sha256": video_hash,
            "captions_sha256": captions_hash,
            "reviewer_id": "independent-reviewer",
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "decision": "approve", "complete_video_reviewed": True,
        }
        self._json("review-decision.json", {
            "record": record,
            "signature_ed25519": base64.b64encode(self.private.sign(_canonical(record))).decode(),
        })
        self._json("rayvan-short.review.json", {
            "candidate_id": self.candidate["content_id"],
            "approved": False, "production_ready": False, "published": False,
            "video_sha256": video_hash,
            "render": {"quality_check": "passed", "published": False,
                       "resolution": "1080x1920", "caption_count": 2, "duration_seconds": 55,
                       "caption_qa": caption_qa},
        })
    def test_valid_signed_bundle_remains_not_publishable(self):
        result = verify_review_bundle(self.root, self.public)
        self.assertEqual(result["status"], "authenticated_review_verified_not_production_approved")
        self.assertFalse(result["production_approved"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["published"])

    def test_signed_review_rejects_exact_publisher_duration_boundaries(self):
        for invalid_duration in (50.0, 60.0):
            with self.subTest(duration=invalid_duration):
                self._write_bundle()
                captions = json.loads((self.root / "rayvan-short.captions.json").read_text())
                captions["duration_seconds"] = invalid_duration
                self._json("rayvan-short.captions.json", captions)
                review = json.loads((self.root / "rayvan-short.review.json").read_text())
                review["render"]["duration_seconds"] = invalid_duration
                self._json("rayvan-short.review.json", review)
                decision = json.loads((self.root / "review-decision.json").read_text())
                record = decision["record"]
                record["captions_sha256"] = hashlib.sha256(
                    (self.root / "rayvan-short.captions.json").read_bytes()).hexdigest()
                decision["signature_ed25519"] = base64.b64encode(
                    self.private.sign(_canonical(record))).decode()
                self._json("review-decision.json", decision)
                with self.assertRaisesRegex(ValueError, "strictly between 50 and 60"):
                    verify_review_bundle(self.root, self.public)

    def test_signed_review_rejects_missing_burned_in_caption_qa(self):
        captions = json.loads((self.root / "rayvan-short.captions.json").read_text())
        captions.pop("caption_qa")
        self._json("rayvan-short.captions.json", captions)
        decision = json.loads((self.root / "review-decision.json").read_text())
        record = decision["record"]
        record["captions_sha256"] = hashlib.sha256(
            (self.root / "rayvan-short.captions.json").read_bytes()).hexdigest()
        decision["signature_ed25519"] = base64.b64encode(
            self.private.sign(_canonical(record))).decode()
        self._json("review-decision.json", decision)
        with self.assertRaisesRegex(ValueError, "burned_in_caption_qa_missing_or_incomplete"):
            verify_review_bundle(self.root, self.public)

    def test_candidate_cannot_be_marked_production_ready(self):
        self.candidate["production_ready"] = True
        self._write_bundle()
        with self.assertRaisesRegex(ValueError, "production_ready"):
            verify_review_bundle(self.root, self.public)

    def test_tampered_candidate_hash_is_rejected(self):
        self.candidate["title"] = "Changed after review"
        self._json("candidate.json", self.candidate)
        with self.assertRaisesRegex(ValueError, "candidate hash"):
            verify_review_bundle(self.root, self.public)

    def test_tampered_mp4_is_rejected(self):
        (self.root / "rayvan-short.mp4").write_bytes(b"x" * 4096)
        with self.assertRaisesRegex(ValueError, "MP4 hash"):
            verify_review_bundle(self.root, self.public)

    def test_tampered_caption_sidecar_is_rejected(self):
        captions = json.loads((self.root / "rayvan-short.captions.json").read_text())
        captions["captions"][0]["caption"] = "Changed after review"
        self._json("rayvan-short.captions.json", captions)
        with self.assertRaisesRegex(ValueError, "caption sidecar hash"):
            verify_review_bundle(self.root, self.public)

    def test_wrong_reviewer_key_is_rejected(self):
        wrong = Ed25519PrivateKey.generate().public_key().public_bytes(
            encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
        with self.assertRaisesRegex(ValueError, "signature is invalid"):
            verify_review_bundle(self.root, base64.b64encode(wrong).decode())

    def test_unsigned_decision_is_rejected(self):
        self._json("review-decision.json", {"record": {}, "signature_ed25519": ""})
        with self.assertRaisesRegex(ValueError, "record schema"):
            verify_review_bundle(self.root, self.public)

    def test_invalid_caption_timing_is_rejected(self):
        captions = json.loads((self.root / "rayvan-short.captions.json").read_text())
        captions["captions"][1]["start"] = 1
        self._json("rayvan-short.captions.json", captions)
        # Re-sign the deliberately invalid sidecar so this test reaches the
        # timing validator rather than the independent tamper detector.
        decision = json.loads((self.root / "review-decision.json").read_text())
        record = decision["record"]
        record["captions_sha256"] = hashlib.sha256(
            (self.root / "rayvan-short.captions.json").read_bytes()).hexdigest()
        decision["signature_ed25519"] = base64.b64encode(
            self.private.sign(_canonical(record))).decode()
        self._json("review-decision.json", decision)
        with self.assertRaisesRegex(ValueError, "timing"):
            verify_review_bundle(self.root, self.public)


if __name__ == "__main__":
    unittest.main()
