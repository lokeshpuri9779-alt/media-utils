import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.editorial_review_journal import record_review


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.story = {"content_id": "story-1", "kind": "authored_causal_story",
                      "production_ready": True, "story_beats": []}

    def test_rejection_is_recorded_without_approval(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reviews.json"
            result = record_review(self.story, {"approved": False, "issues": ["policy"]}, path)
            self.assertFalse(result["approved"])
            self.assertIsNone(result["record"])
            self.assertEqual(len(json.loads(path.read_text())["reviews"]), 1)

    def test_rejected_story_snapshot_becomes_novelty_history(self):
        from astra_v2.editorial_review_journal import rejected_review_history
        story = {
            **self.story,
            "title": "The Bell at the Flooded Crossing",
            "answer": "A fox and an otter find a safer route.",
            "plot_fingerprint": "plot-fingerprint-1",
            "plot_key": "flooded-crossing-rescue",
            "story_beats": [{"speech": "A fox follows the riverbank.", "visual": "fox"}],
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reviews.json"
            record_review(story, {"approved": False, "issues": ["narrative_duplicate"]}, path)
            records = rejected_review_history(path)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["title"], story["title"])
        self.assertEqual(records[0]["plot_fingerprint"], "plot-fingerprint-1")
        self.assertEqual(records[0]["story_beats"][0]["speech"], "A fox follows the riverbank.")

    def test_transient_reviewer_outage_does_not_blacklist_candidate(self):
        from astra_v2.editorial_review_journal import rejected_review_history
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reviews.json"
            record_review(self.story, {
                "approved": False,
                "issues": [
                    "review_failed:HTTP_503",
                    "review_provider:provider_unavailable",
                    "reviewer_unavailable",
                ],
            }, path)
            self.assertEqual(rejected_review_history(path), [])

    def test_legacy_rejection_without_snapshot_still_excludes_identity(self):
        from astra_v2.editorial_review_journal import rejected_review_history
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reviews.json"
            path.write_text(json.dumps({"reviews": [{
                "content_id": "rayvan-openrouter-0123456789abcdef0123",
                "approved": False,
                "issues": ["narrative_duplicate"],
            }]}), encoding="utf-8")
            records = rejected_review_history(path)
        self.assertEqual(records[0]["content_id"], "rayvan-openrouter-0123456789abcdef0123")
        self.assertEqual(records[0]["story_beats"], [])

    def test_duplicate_identity_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reviews.json"
            verdict = {"approved": False, "issues": ["not_ready"]}
            record_review(self.story, verdict, path)
            with self.assertRaises(ValueError):
                record_review(self.story, verdict, path)

    def test_approval_requires_manifest_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reviews.json"
            with patch("astra_v2.editorial_review_journal.review_decision", return_value=["blocked"]):
                with self.assertRaises(ValueError):
                    record_review(self.story, {"approved": True, "record": {
                        "content_id": "story-1", "decision": "approve"}}, path)
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
