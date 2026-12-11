"""Regression tests for the caption-only review bundle integrity contract."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from astra_v2.caption_handoff_contract import verify_review_bundle


class CaptionHandoffContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.candidate = {
            "content_id": "rayvan-test-caption-001",
            "title": "Test caption short",
            "approved": False,
            "production_ready": False,
            "published": False,
        }
        self.video = b"v" * 4096
        (self.root / "rayvan-short.mp4").write_bytes(self.video)
        self._write_bundle()

    def tearDown(self):
        self.tmp.cleanup()

    def _write_bundle(self):
        canonical = json.dumps(self.candidate, sort_keys=True, ensure_ascii=False,
                               separators=(",", ":")).encode()
        candidate_hash = hashlib.sha256(canonical).hexdigest()
        video_hash = hashlib.sha256(self.video).hexdigest()
        self._json("candidate.json", self.candidate)
        self._json("review-decision.json", {
            "decision": "approve_for_review_render",
            "candidate_id": self.candidate["content_id"],
            "candidate_sha256": candidate_hash,
            "video_sha256": video_hash,
            "generation_run_id": "12345",
            "reviewer": "reviewer-account",
            "attestation": "I inspected the candidate and complete rendered video.",
            "production_approved": False,
            "published": False,
        })
        self._json("rayvan-short.review.json", {
            "candidate_id": self.candidate["content_id"],
            "approved": False, "production_ready": False, "published": False,
            "video_sha256": video_hash,
            "render": {
                "quality_check": "passed", "published": False,
                "resolution": "1080x1920", "caption_count": 2,
            },
        })
        self._json("rayvan-short.captions.json", {
            "fps": 30, "duration_seconds": 30,
            "captions": [
                {"caption": "First phrase", "start": 0, "end": 2.5},
                {"caption": "Second phrase", "start": 2.5, "end": 5},
            ],
        })

    def _json(self, name, value):
        (self.root / name).write_text(json.dumps(value), encoding="utf-8")

    def test_valid_review_bundle_never_becomes_publishable(self):
        result = verify_review_bundle(self.root)
        self.assertEqual(result["status"], "review_render_verified_not_production_approved")
        self.assertTrue(result["eligible_for_production_review"])
        self.assertFalse(result["production_approved"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["published"])

    def test_candidate_cannot_be_marked_production_ready(self):
        self.candidate["production_ready"] = True
        self._write_bundle()
        with self.assertRaisesRegex(ValueError, "production_ready"):
            verify_review_bundle(self.root)

    def test_tampered_candidate_hash_is_rejected(self):
        self.candidate["title"] = "Changed after review"
        self._json("candidate.json", self.candidate)
        with self.assertRaisesRegex(ValueError, "candidate hash"):
            verify_review_bundle(self.root)

    def test_tampered_mp4_is_rejected(self):
        (self.root / "rayvan-short.mp4").write_bytes(b"x" * 4096)
        with self.assertRaisesRegex(ValueError, "MP4 hash"):
            verify_review_bundle(self.root)

    def test_missing_human_attestation_is_rejected(self):
        decision = json.loads((self.root / "review-decision.json").read_text())
        decision["attestation"] = "no"
        self._json("review-decision.json", decision)
        with self.assertRaisesRegex(ValueError, "attestation"):
            verify_review_bundle(self.root)

    def test_invalid_caption_timing_is_rejected(self):
        captions = json.loads((self.root / "rayvan-short.captions.json").read_text())
        captions["captions"][1]["start"] = 1
        self._json("rayvan-short.captions.json", captions)
        with self.assertRaisesRegex(ValueError, "timing"):
            verify_review_bundle(self.root)

    def test_review_render_decision_cannot_claim_production_approval(self):
        decision = json.loads((self.root / "review-decision.json").read_text())
        decision["production_approved"] = True
        self._json("review-decision.json", decision)
        with self.assertRaisesRegex(ValueError, "cannot grant production approval"):
            verify_review_bundle(self.root)


if __name__ == "__main__":
    unittest.main()
