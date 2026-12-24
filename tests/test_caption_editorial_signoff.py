"""Tests for the separate second-person editorial signoff gate."""
import base64
import json
import os
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_production_review_packet import build_production_review_packet
from astra_v2.caption_batch_aggregator import source_alignment_manifest
from astra_v2.caption_editorial_signoff import (
    sign_caption_editorial_approval, verify_caption_editorial_approval,
    _validate_source_evidence,
)
class CaptionEditorialSignoffTests(unittest.TestCase):
    def setUp(self):
        import base64 as b64
        import hashlib
        import tempfile
        from datetime import datetime, timezone
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.independent_private = Ed25519PrivateKey.generate()
        self.public = b64.b64encode(self.independent_private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        candidate = {
            "content_id": "rayvan-caption-editorial-test",
            "title": "A small puzzle with a surprising answer",
            "content_type": "brain_puzzle",
            "research_sources": [],
            "approved": False, "production_ready": False, "published": False,
        }
        (self.root / "candidate.json").write_text(json.dumps(candidate), encoding="utf-8")
        video = b"v" * 4096
        (self.root / "rayvan-short.mp4").write_bytes(video)
        captions = {"fps": 30, "duration_seconds": 30, "burned_in": True,
                    "overlay_method": "ffmpeg_video_overlay",
                    "caption_coverage_complete": True, "captioned_words": 3,
                    "captions": [{"caption": "A readable phrase", "start": 0, "end": 4}]}
        (self.root / "rayvan-short.captions.json").write_text(json.dumps(captions), encoding="utf-8")
        video_hash = hashlib.sha256(video).hexdigest()
        captions_hash = hashlib.sha256((self.root / "rayvan-short.captions.json").read_bytes()).hexdigest()
        self._write("rayvan-short.review.json", {
            "candidate_id": candidate["content_id"],
            "approved": False, "production_ready": False, "published": False,
            "video_sha256": video_hash,
            "render": {"quality_check": "passed", "published": False,
                       "resolution": "1080x1920", "caption_count": 1,
                       "duration_seconds": 30, "burned_in_captions": True,
                       "caption_coverage_complete": True},
        })
        record = {
            "schema_version": 1, "candidate_id": candidate["content_id"],
            "candidate_sha256": hashlib.sha256(_canonical(candidate)).hexdigest(),
            "video_sha256": video_hash, "captions_sha256": captions_hash,
            "reviewer_id": "independent-reviewer",
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "decision": "approve", "complete_video_reviewed": True,
        }
        self._write("review-decision.json", {
            "record": record,
            "signature_ed25519": b64.b64encode(self.independent_private.sign(_canonical(record))).decode(),
        })
        build_production_review_packet(self.root, self.public)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, value):
        (self.root / name).write_text(json.dumps(value), encoding="utf-8")
        self.editor_private = Ed25519PrivateKey.generate()
        self.editor_private_path = self.root / "editor.pem"
        self.editor_private_path.write_bytes(self.editor_private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
        if os.name == "posix":
            self.editor_private_path.chmod(0o600)
        self.editor_public_path = self.root / "editor.pub"
        self.editor_public = base64.b64encode(
            self.editor_private.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        self.editor_public_path.write_text(self.editor_public, encoding="ascii")
        self.checklist = {
            "content_accuracy": True,
            "claim_and_source_verification": "not_applicable",
            "title_and_description": True,
            "audience_and_policy_suitability": True,
            "audio_and_caption_readability": True,
            "rights_and_originality": True,
        }

    def _sign(self, reviewer="editor-reviewer"):
        return sign_caption_editorial_approval(
            bundle_dir=self.root,
            independent_public_key=self.public,
            editorial_private_key=self.editor_private_path,
            editorial_public_key=self.editor_public_path,
            reviewer_id=reviewer,
            checklist=self.checklist,
        )

    def _factual_candidate(self, sources):
        candidate = json.loads((self.root / "candidate.json").read_text())
        candidate["content_type"] = "science_explained"
        candidate["premise"] = "The Zeigarnik effect describes how unfinished tasks remain more memorable than completed tasks."
        candidate["question"] = "Why can unfinished tasks remain in memory?"
        candidate["performance_scenes"] = [
            {"role": "curiosity_hook", "speech": "Have you ever left a task unfinished?"},
            {"role": "surprising_fact", "speech": "The Zeigarnik effect describes why unfinished tasks remain more memorable than completed tasks."},
            {"role": "explanation", "speech": "Research on the Zeigarnik effect connects incomplete tasks with stronger recall than completed tasks."},
            {"role": "why_it_matters", "speech": "The effect can help explain why unfinished tasks stay memorable."},
        ]
        candidate["research_sources"] = sources
        return candidate

    def _factual_packet(self, sources):
        packet = json.loads((self.root / "production-review-packet.json").read_text())
        candidate = self._factual_candidate(sources)
        packet["content_type"] = "science_explained"
        packet["research_sources"] = sources
        packet["research_source_count"] = len(sources)
        packet["source_alignment"] = source_alignment_manifest(candidate)
        packet["editorial_review"]["checks"]["claim_and_source_verification"] = "pending"
        return packet, candidate

    def _validate_factual_packet(self, sources):
        packet, candidate = self._factual_packet(sources)
        return _validate_source_evidence(packet, candidate)

    def test_source_free_factual_lane_is_blocked_from_editorial_signoff(self):
        with self.assertRaisesRegex(
                ValueError, "editorial_factual_source_evidence_missing"):
            self._validate_factual_packet([])

    def test_malformed_factual_source_record_is_blocked(self):
        source = {
            "title": "A source title",
            "url": "not-a-valid-url",
            "publisher": "Publisher",
            "publisher_domain": "example.org",
            "summary": "A sufficiently detailed source summary with more than forty characters and enough context to assess the factual claim.",
        }
        with self.assertRaisesRegex(
                ValueError, "editorial_factual_source_record_invalid"):
            self._validate_factual_packet([source])

    def test_factual_lane_accepts_collector_source_field(self):
        # trend_source_collector emits publisher identity under "source".
        source = {
            "title": "A source title",
            "url": "https://example.org/research",
            "source": "Example Research Publisher",
            "publisher_domain": "example.org",
            "summary": "The Zeigarnik effect describes why unfinished tasks remain memorable and how incomplete tasks influence memory, recall, and task completion compared with completed tasks. Researchers discuss this pattern in studies of memory and attention.",
        }
        _validate_source_evidence(self._factual_packet([source]))

    def test_google_news_redirect_is_not_a_direct_publisher_source(self):
        source = {
            "title": "A source title",
            "url": "https://news.google.com/rss/articles/example",
            "publisher": "Example Research Publisher",
            "publisher_domain": "example.org",
            "summary": "The Zeigarnik effect describes why unfinished tasks remain memorable and how incomplete tasks influence memory, recall, and task completion compared with completed tasks. Researchers discuss this pattern in studies of memory and attention.",
        }
        with self.assertRaisesRegex(
                ValueError, "editorial_factual_source_record_invalid"):
            _validate_source_evidence(self._factual_packet([source]))

    def test_html_title_only_snippet_is_not_substantive_source_evidence(self):
        source = {
            "title": "A source title",
            "url": "https://example.org/research",
            "publisher": "Example Research Publisher",
            "publisher_domain": "example.org",
            "summary": "<a href='https://example.org/research'>A source title</a> Publisher",
        }
        with self.assertRaisesRegex(
                ValueError, "editorial_factual_source_record_invalid"):
            _validate_source_evidence(self._factual_packet([source]))

    def test_factual_lane_requires_auditable_source_metadata(self):
        source = {
            "title": "A source title",
            "url": "https://example.org/research",
            "publisher": "Example Research Publisher",
            "publisher_domain": "example.org",
            "summary": "The Zeigarnik effect describes why unfinished tasks remain memorable and how incomplete tasks influence memory, recall, and task completion compared with completed tasks. Researchers discuss this pattern in studies of memory and attention.",
        }
        _validate_source_evidence(self._factual_packet([source]))

    def test_packet_source_manifest_must_match_candidate(self):
        source = {
            "title": "A source title",
            "url": "https://example.org/research",
            "publisher": "Example Research Publisher",
            "publisher_domain": "example.org",
            "summary": "The Zeigarnik effect describes why unfinished tasks remain memorable and how incomplete tasks influence memory, recall, and task completion compared with completed tasks. Researchers discuss this pattern in studies of memory and attention.",
        }
        packet, candidate = self._factual_packet([source])
        candidate["research_sources"] = json.loads(json.dumps([source]))
        _validate_source_evidence(packet, candidate)
        packet["research_sources"][0]["title"] = "Substituted source"
        with self.assertRaisesRegex(
                ValueError, "editorial_source_manifest_candidate_mismatch"):
            _validate_source_evidence(packet, candidate)

    def test_factual_lane_requires_source_verification_to_remain_applicable(self):
        packet, candidate = self._factual_packet([{
            "title": "A source title",
            "url": "https://example.org/research",
            "publisher": "Example Research Publisher",
            "publisher_domain": "example.org",
            "summary": "The Zeigarnik effect describes why unfinished tasks remain memorable and how incomplete tasks influence memory, recall, and task completion compared with completed tasks. Researchers discuss this pattern in studies of memory and attention.",
        }])
        packet["editorial_review"]["checks"]["claim_and_source_verification"] = "not_applicable"
        with self.assertRaisesRegex(
                ValueError, "editorial_source_verification_applicability_mismatch"):
            _validate_source_evidence(packet, candidate)

    def test_factual_lane_blocks_unrelated_source_summaries(self):
        sources = [
            {
                "title": "A reporting checklist for behavioural science research",
                "url": "https://nature.example/research-checklist",
                "publisher": "Nature Example",
                "publisher_domain": "nature.example",
                "summary": "This article discusses transparent reporting practices for behavioural science and language model research, including reproducibility, research methods, and publication standards.",
            },
            {
                "title": "How research spending affects productivity",
                "url": "https://forbes.example/research-spending",
                "publisher": "Forbes Example",
                "publisher_domain": "forbes.example",
                "summary": "This report examines research budgets, business productivity, economic investment, and changes in corporate spending across industries.",
            },
        ]
        packet, candidate = self._factual_packet(sources)
        candidate["premise"] = "Imagine a world where an unmarked button on a vending machine changes a person's access to essential supplies."
        candidate["question"] = "Why can a small design choice change behaviour?"
        candidate["performance_scenes"] = [
            {"role": "curiosity_hook", "speech": "Have you noticed small buttons on vending machines?"},
            {"role": "surprising_fact", "speech": "A study found that the placement of an unmarked button on a vending machine can influence people's snack choices."},
            {"role": "explanation", "speech": "Researchers discovered that subtle design changes alter perceived value and encourage repeated purchases."},
        ]
        packet["source_alignment"] = source_alignment_manifest(candidate)
        with self.assertRaisesRegex(ValueError, "editorial_claim_source_alignment_missing"):
            _validate_source_evidence(packet, candidate)

    def test_factual_lane_rejects_tampered_source_alignment_manifest(self):
        source = {
            "title": "A source title",
            "url": "https://example.org/research",
            "publisher": "Example Research Publisher",
            "publisher_domain": "example.org",
            "summary": "The Zeigarnik effect describes why unfinished tasks remain memorable and how incomplete tasks influence memory, recall, and task completion compared with completed tasks. Researchers discuss this pattern in studies of memory and attention.",
        }
        packet, candidate = self._factual_packet([source])
        packet["source_alignment"]["status"] = "tampered"
        with self.assertRaisesRegex(ValueError, "editorial_claim_source_alignment_manifest_mismatch"):
            _validate_source_evidence(packet, candidate)

    def test_distinct_editorial_signoff_is_verified_but_not_production_approval(self):
        result = self._sign()
        self.assertEqual(result["status"], "editorial_review_signed")
        self.assertTrue(result["editorial_approval_recorded"])
        self.assertFalse(result["production_approval"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["published"])
        verified = verify_caption_editorial_approval(
            self.root, self.public, self.editor_public)
        self.assertTrue(verified["verified"])
        self.assertFalse(verified["production_ready"])

    def test_same_person_cannot_sign_both_stages(self):
        with self.assertRaisesRegex(ValueError, "must_be_independent"):
            self._sign("independent-reviewer")

    def test_incomplete_checklist_cannot_sign(self):
        self.checklist["content_accuracy"] = False
        with self.assertRaisesRegex(ValueError, "checklist_incomplete"):
            self._sign()

    def test_packet_tampering_invalidates_editorial_signature(self):
        self._sign()
        packet_path = self.root / "production-review-packet.json"
        packet = json.loads(packet_path.read_text())
        packet["title"] = "Changed after editorial approval"
        packet_path.write_text(json.dumps(packet), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "evidence_hash_mismatch"):
            verify_caption_editorial_approval(self.root, self.public, self.editor_public)

    def test_wrong_editorial_public_key_rejected(self):
        self._sign()
        wrong = Ed25519PrivateKey.generate().public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        with self.assertRaisesRegex(ValueError, "signature_invalid"):
            verify_caption_editorial_approval(
                self.root, self.public, base64.b64encode(wrong).decode())

    def test_existing_editorial_decision_never_overwritten(self):
        target = self.root / "editorial-decision.json"
        target.write_text("keep-me", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "already_exists"):
            self._sign()
        self.assertEqual(target.read_text(), "keep-me")


if __name__ == "__main__":
    unittest.main()
