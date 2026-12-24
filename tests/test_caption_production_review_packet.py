"""Tests for the separate, non-publishing caption editorial handoff packet."""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_production_review_packet import build_production_review_packet


class CaptionProductionReviewPacketTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.private = Ed25519PrivateKey.generate()
        self.public = base64.b64encode(self.private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        self.candidate = {
            "content_id": "rayvan-caption-editorial-test",
            "title": "A small puzzle with a surprising answer",
            "content_type": "brain_puzzle",
            "research_sources": [],
            "approved": False, "production_ready": False, "published": False,
        }
        (self.root / "candidate.json").write_text(
            json.dumps(self.candidate), encoding="utf-8")
        video = b"v" * 4096
        (self.root / "rayvan-short.mp4").write_bytes(video)
        captions = {
            "fps": 30, "duration_seconds": 30,
            "burned_in": True, "overlay_method": "ffmpeg_video_overlay",
            "caption_coverage_complete": True, "captioned_words": 3,
            "captions": [{"caption": "A readable phrase", "start": 0, "end": 4}],
        }
        (self.root / "rayvan-short.captions.json").write_text(
            json.dumps(captions), encoding="utf-8")
        candidate_hash = hashlib.sha256(_canonical(self.candidate)).hexdigest()
        video_hash = hashlib.sha256(video).hexdigest()
        captions_hash = hashlib.sha256(
            (self.root / "rayvan-short.captions.json").read_bytes()).hexdigest()
        self._write("rayvan-short.review.json", {
            "candidate_id": self.candidate["content_id"],
            "approved": False, "production_ready": False, "published": False,
            "video_sha256": video_hash,
            "render": {"quality_check": "passed", "published": False,
                       "resolution": "1080x1920", "caption_count": 1,
                       "duration_seconds": 30, "burned_in_captions": True,
                       "caption_coverage_complete": True},
        })
        record = {
            "schema_version": 1,
            "candidate_id": self.candidate["content_id"],
            "candidate_sha256": candidate_hash,
            "video_sha256": video_hash,
            "captions_sha256": captions_hash,
            "reviewer_id": "independent-reviewer",
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "decision": "approve",
            "complete_video_reviewed": True,
        }
        self._write("review-decision.json", {
            "record": record,
            "signature_ed25519": base64.b64encode(
                self.private.sign(_canonical(record))).decode(),
        })

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, value):
        (self.root / name).write_text(json.dumps(value), encoding="utf-8")

    def test_creates_editorial_packet_without_approving_production(self):
        result = build_production_review_packet(self.root, self.public)
        self.assertEqual(result["status"], "editorial_review_packet_created")
        self.assertTrue(result["editorial_review_pending"])
        self.assertFalse(result["production_approval"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["published"])
        packet = json.loads((self.root / "production-review-packet.json").read_text())
        self.assertEqual(packet["editorial_review"]["status"], "pending")
        self.assertTrue(packet["editorial_review"]["required"])
        self.assertEqual(packet["caption_duration_profile"], "legacy_review_28_40_v1")
        self.assertFalse(packet["production_ready"])

    def test_refuses_to_overwrite_existing_packet(self):
        target = self.root / "production-review-packet.json"
        target.write_text("keep-me", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "already exists"):
            build_production_review_packet(self.root, self.public)
        self.assertEqual(target.read_text(), "keep-me")

    def test_rejects_tampered_candidate_after_signed_review(self):
        changed = dict(self.candidate, title="Changed after reviewer signed")
        self._write("candidate.json", changed)
        with self.assertRaisesRegex(ValueError, "candidate hash"):
            build_production_review_packet(self.root, self.public)

    def test_factual_lane_does_not_require_source_evidence(self):
        changed = dict(self.candidate, content_type="science_explained")
        self._write("candidate.json", changed)
        # Re-sign candidate to isolate the missing-source validation.
        record = json.loads((self.root / "review-decision.json").read_text())["record"]
        record["candidate_sha256"] = hashlib.sha256(_canonical(changed)).hexdigest()
        self._write("review-decision.json", {
            "record": record,
            "signature_ed25519": base64.b64encode(
                self.private.sign(_canonical(record))).decode(),
        })
        result = build_production_review_packet(self.root, self.public)
        self.assertEqual(result["status"], "editorial_review_packet_created")
        packet = json.loads((self.root / "production-review-packet.json").read_text())
        self.assertEqual(packet["research_source_count"], 0)
        self.assertFalse(packet["source_alignment"]["all_factual_claims_have_candidate_source"])
        self.assertFalse(packet["source_alignment"]["automated_verification"])
        self.assertEqual(
            packet["editorial_review"]["checks"]["claim_and_source_verification"],
            "pending")

    def test_factual_lane_rechecks_distinct_fresh_sources(self):
        now = datetime.now(timezone.utc).isoformat()
        sources = [
            {"title": "Evidence one", "url": "https://alpha.example/a",
             "published": now, "publisher": "Alpha News",
             "publisher_domain": "alpha.example", "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
            {"title": "Evidence two", "url": "https://beta.example/b",
             "published": now, "publisher": "Beta News",
             "publisher_domain": "beta.example", "summary": "Independent reporting explains the subject, identifies relevant evidence, describes the measured outcome, and clarifies important limitations for readers and decision makers."},
        ]
        changed = dict(self.candidate, content_type="science_explained",
                       research_sources=sources)
        self._write("candidate.json", changed)
        record = json.loads((self.root / "review-decision.json").read_text())["record"]
        record["candidate_sha256"] = hashlib.sha256(_canonical(changed)).hexdigest()
        self._write("review-decision.json", {
            "record": record,
            "signature_ed25519": base64.b64encode(
                self.private.sign(_canonical(record))).decode(),
        })
        result = build_production_review_packet(self.root, self.public)
        self.assertEqual(result["status"], "editorial_review_packet_created")
        packet = json.loads((self.root / "production-review-packet.json").read_text())
        self.assertEqual(packet["research_source_count"], 2)
        self.assertFalse(packet["source_alignment"]["all_factual_claims_have_candidate_source"])
        self.assertEqual(
            packet["editorial_review"]["checks"]["claim_and_source_verification"],
            "pending")


if __name__ == "__main__":
    unittest.main()
