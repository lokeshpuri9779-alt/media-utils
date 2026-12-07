import json
import tempfile
import unittest
from pathlib import Path

from tools.astra_cinematic_background_review_decisions import record_decisions


class CinematicBackgroundReviewDecisionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.manifest = self.root / "art/cinematic-background-intake.json"
        self.manifest.parent.mkdir(parents=True)
        self.asset = {
            "id": "observatory-a1", "scene": "observatory",
            "status": "pending_review", "sha256": "a" * 64,
        }
        self.manifest.write_text(json.dumps({"assets": [self.asset]}))
        self.decisions = self.root / "decisions.json"
        self.output = self.root / "review/ledger.json"

    def tearDown(self):
        self.temp.cleanup()

    def test_records_approve_without_changing_manifest_or_authorizing_render(self):
        self.decisions.write_text(json.dumps([{
            "asset_id": "observatory-a1", "sha256": "a" * 64,
            "decision": "approve", "note": "Good wide background",
        }]))
        before = self.manifest.read_text()
        result = record_decisions(self.manifest, self.decisions, self.output,
                                  reviewer="human reviewer")
        self.assertEqual(result["records"][0]["review_status"], "human_approved")
        self.assertFalse(result["production_manifest_modified"])
        self.assertFalse(result["production_approval_changed"])
        self.assertFalse(result["render_authorized"])
        self.assertFalse(result["publication_authorized"])
        self.assertEqual(self.manifest.read_text(), before)

    def test_accepts_exported_template_wrapper_directly(self):
        self.decisions.write_text(json.dumps({
            "schema": "astra.cinematic-background-human-review-template.v1",
            "decisions": [{
                "asset_id": "observatory-a1", "sha256": "a" * 64,
                "decision": "approve", "note": "Reviewed visually",
            }],
        }))
        result = record_decisions(self.manifest, self.decisions, self.output,
                                  reviewer="reviewer")
        self.assertEqual(result["record_count"], 1)
        self.assertEqual(result["records"][0]["review_status"], "human_approved")

    def test_supports_reject_and_hold(self):
        self.decisions.write_text(json.dumps([
            {"asset_id": "observatory-a1", "sha256": "a" * 64, "decision": "hold"}
        ]))
        result = record_decisions(self.manifest, self.decisions, self.output,
                                  reviewer="reviewer")
        self.assertEqual(result["records"][0]["review_status"], "on_hold")

    def test_rejects_hash_mismatch_and_duplicate_decisions(self):
        self.decisions.write_text(json.dumps([
            {"asset_id": "observatory-a1", "sha256": "b" * 64, "decision": "approve"}
        ]))
        with self.assertRaisesRegex(ValueError, "asset_hash_mismatch"):
            record_decisions(self.manifest, self.decisions, self.output, reviewer="reviewer")
        self.decisions.write_text(json.dumps([
            {"asset_id": "observatory-a1", "sha256": "a" * 64, "decision": "hold"},
            {"asset_id": "observatory-a1", "sha256": "a" * 64, "decision": "reject"},
        ]))
        with self.assertRaisesRegex(ValueError, "duplicate_asset_decision"):
            record_decisions(self.manifest, self.decisions, self.output, reviewer="reviewer")

    def test_requires_reviewer_and_valid_decision(self):
        self.decisions.write_text(json.dumps([
            {"asset_id": "observatory-a1", "sha256": "a" * 64, "decision": "maybe"}
        ]))
        with self.assertRaisesRegex(ValueError, "reviewer_required"):
            record_decisions(self.manifest, self.decisions, self.output, reviewer=" ")
        with self.assertRaisesRegex(ValueError, "invalid_decision_value"):
            record_decisions(self.manifest, self.decisions, self.output, reviewer="reviewer")


if __name__ == "__main__":
    unittest.main()
