import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.astra_renderer_manifest import build


class AstraRendererManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.candidate = self.root / "candidate.json"
        self.video = self.root / "sample.mp4"
        self.video.write_bytes(b"v" * 12001)
        self.candidate.write_text(json.dumps({
            "content_id": "astra-story-42",
            "approved": False,
            "production_ready": False,
            "published": False,
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_builds_burned_caption_manifest_with_hash_and_sources(self):
        sources = self.root / "sources.json"
        sources.write_text(json.dumps([
            {
                "title": "Publisher article",
                "url": "https://example.org/story",
                "publisher": "Example News",
                "publisher_domain": "example.org",
                "published": "2026-12-28T05:00:00+00:00",
                "summary": "A source-authored context paragraph for human verification.",
            }
        ]), encoding="utf-8")
        result = build(str(self.candidate), str(self.video), str(sources))
        self.assertEqual(result["story_id"], "astra-story-42")
        self.assertEqual(result["caption_mode"], "burned_in")
        self.assertEqual(result["sources"], [{
            "title": "Publisher article",
            "url": "https://example.org/story",
            "publisher": "Example News",
            "publisher_domain": "example.org",
            "published": "2026-12-28T05:00:00+00:00",
            "summary": "A source-authored context paragraph for human verification.",
        }])
        self.assertEqual(result["artifact_sha256"], hashlib.sha256(self.video.read_bytes()).hexdigest())
        self.assertFalse(result["published"])

    def test_missing_source_file_is_empty_not_fabricated(self):
        result = build(str(self.candidate), str(self.video), str(self.root / "missing.json"))
        self.assertEqual(result["sources"], [])
        self.assertEqual(result["source_policy"], "required")

    def test_explicit_creative_editorial_evidence_allows_source_exemption(self):
        candidate = json.loads(self.candidate.read_text())
        candidate["editorial_evidence"] = {
            "classification": "creative_lane",
            "source_context_status": "not_applicable",
            "human_fact_check_required": False,
            "publication_blocked": False,
        }
        self.candidate.write_text(json.dumps(candidate))
        result = build(str(self.candidate), str(self.video))
        self.assertEqual(result["source_policy"], "creative_nonfactual_exempt")

    def test_approved_candidate_is_rejected(self):
        candidate = json.loads(self.candidate.read_text())
        candidate["approved"] = True
        self.candidate.write_text(json.dumps(candidate))
        with self.assertRaisesRegex(ValueError, "approved=false"):
            build(str(self.candidate), str(self.video))

    def test_candidate_identity_is_required(self):
        candidate = json.loads(self.candidate.read_text())
        candidate.pop("content_id")
        self.candidate.write_text(json.dumps(candidate))
        with self.assertRaisesRegex(ValueError, "stable story identity"):
            build(str(self.candidate), str(self.video))


if __name__ == "__main__":
    unittest.main()
