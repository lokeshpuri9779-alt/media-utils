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
from astra_v2.caption_duration_profiles import PUBLISHER_SHORT
from astra_v2.caption_production_approval import _caption_qa_summary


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
        duration = 55 if self.candidate.get("caption_duration_profile") == PUBLISHER_SHORT else 30
        caption_metadata = {"fps": 30, "duration_seconds": duration,
            "burned_in": True, "overlay_method": "ffmpeg_video_overlay",
            "caption_coverage_complete": True, "captioned_words": 4,
            "captions": [
                {"caption": "First phrase", "start": 0, "end": 2.5},
                {"caption": "Second phrase", "start": 2.5, "end": 5},
            ]}
        if "caption_duration_profile" in self.candidate:
            caption_metadata["caption_duration_profile"] = self.candidate["caption_duration_profile"]
        self._json("rayvan-short.captions.json", caption_metadata)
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
                       "resolution": "1080x1920", "caption_count": 2, "duration_seconds": duration,
                       "burned_in_captions": True, "caption_coverage_complete": True,
                       **({"caption_duration_profile": self.candidate["caption_duration_profile"]}
                          if "caption_duration_profile" in self.candidate else {})},
        })
    def test_valid_signed_bundle_remains_not_publishable(self):
        result = verify_review_bundle(self.root, self.public)
        self.assertEqual(result["status"], "authenticated_review_verified_not_production_approved")
        self.assertFalse(result["production_approved"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["published"])

    def test_authenticated_sidecar_projects_whole_video_caption_qa(self):
        verified_review = verify_review_bundle(self.root, self.public)
        candidate = json.loads((self.root / "candidate.json").read_text())
        sidecar = json.loads((self.root / "rayvan-short.captions.json").read_text())
        summary = _caption_qa_summary(verified_review, candidate, sidecar, {})
        self.assertEqual(summary, {
            "status": "pass",
            "burned_in": True,
            "coverage_scope": "whole_video_caption_track",
            "caption_coverage_complete": True,
            "scene_coverage_complete": False,
            "scene_coverage_scope": "source_scene_text_mapping_only",
            "scene_count": 0,
            "caption_phrases": 2,
            "covered_words": 4,
            "failures": [],
            "evidence": "signed_caption_sidecar_plus_independent_full_video_and_av_qa",
        })

    def test_caption_qa_summary_rejects_incomplete_authenticated_evidence(self):
        verified_review = verify_review_bundle(self.root, self.public)
        verified_review["caption_coverage_complete"] = False
        with self.assertRaisesRegex(ValueError, "caption_render_qa_not_verified"):
            candidate = json.loads((self.root / "candidate.json").read_text())
            sidecar = json.loads((self.root / "rayvan-short.captions.json").read_text())
            _caption_qa_summary(verified_review, candidate, sidecar, {})

    def test_publisher_profile_is_authenticated_and_remains_not_publishable(self):
        self.candidate["caption_duration_profile"] = PUBLISHER_SHORT
        self._write_bundle()
        result = verify_review_bundle(self.root, self.public)
        self.assertEqual(result["caption_duration_profile"], PUBLISHER_SHORT)
        self.assertFalse(result["production_approved"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["published"])

    def test_sidecar_without_burned_in_caption_attestation_is_rejected(self):
        captions = json.loads((self.root / "rayvan-short.captions.json").read_text())
        captions["burned_in"] = False
        self._json("rayvan-short.captions.json", captions)
        decision = json.loads((self.root / "review-decision.json").read_text())
        record = decision["record"]
        record["captions_sha256"] = hashlib.sha256(
            (self.root / "rayvan-short.captions.json").read_bytes()).hexdigest()
        decision["signature_ed25519"] = base64.b64encode(
            self.private.sign(_canonical(record))).decode()
        self._json("review-decision.json", decision)
        with self.assertRaisesRegex(ValueError, "burned-in caption evidence"):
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
