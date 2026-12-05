import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.validate_background_review_decisions import validate_decisions


class BackgroundReviewDecisionTests(unittest.TestCase):
    def _fixtures(self, root):
        assets = []
        decisions = []
        for index in range(3):
            asset_id = f"background-{index}"
            digest = hashlib.sha256(asset_id.encode()).hexdigest()
            assets.append({"id": asset_id, "sha256": digest, "status": "pending_review"})
            decisions.append({
                "asset_id": asset_id, "sha256": digest, "decision": "approve",
                "reviewer": "Independent reviewer",
                "reviewed_at": "2026-12-05T10:30:00+05:30",
                "review_note": "Clearly depicts the intended scene and has useful composition.",
            })
        packet = root / "packet.zip"
        with zipfile.ZipFile(packet, "w") as archive:
            archive.writestr("review-shortlist.json", json.dumps({
                "schema": "astra.visual.asset.review-shortlist.v1",
                "status": "pending_independent_human_review",
                "production_approved": False, "publication_approved": False,
                "assets": assets,
            }))
        decision_path = root / "decisions.json"
        decision_path.write_text(json.dumps({
            "schema": "astra.visual.asset.review-decisions.v1", "decisions": decisions,
        }), encoding="utf-8")
        return packet, decision_path, decisions

    def test_valid_decisions_create_non_production_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            packet, decisions_path, _ = self._fixtures(Path(temp))
            result = validate_decisions(packet, decisions_path)
            self.assertEqual(result["decisions_recorded"], 3)
            self.assertEqual(result["approved_for_visual_review"], 3)
            self.assertFalse(result["production_approval"])
            self.assertFalse(result["publication_approval"])
            self.assertFalse(result["manifest_modified"])

    def test_missing_decision_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            packet, path, decisions = self._fixtures(Path(temp))
            path.write_text(json.dumps({"schema": "astra.visual.asset.review-decisions.v1",
                                        "decisions": decisions[:-1]}))
            with self.assertRaisesRegex(ValueError, "incomplete_review_decisions"):
                validate_decisions(packet, path)

    def test_hash_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            packet, path, decisions = self._fixtures(Path(temp))
            decisions[0]["sha256"] = "0" * 64
            path.write_text(json.dumps({"schema": "astra.visual.asset.review-decisions.v1",
                                        "decisions": decisions}))
            with self.assertRaisesRegex(ValueError, "review_decision_hash_mismatch"):
                validate_decisions(packet, path)

    def test_naive_timestamp_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            packet, path, decisions = self._fixtures(Path(temp))
            decisions[0]["reviewed_at"] = "2026-12-05T10:30:00"
            path.write_text(json.dumps({"schema": "astra.visual.asset.review-decisions.v1",
                                        "decisions": decisions}))
            with self.assertRaisesRegex(ValueError, "timezone_aware_review_timestamp_required"):
                validate_decisions(packet, path)

    def test_duplicate_or_unknown_asset_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            packet, path, decisions = self._fixtures(Path(temp))
            decisions.append(dict(decisions[0]))
            path.write_text(json.dumps({"schema": "astra.visual.asset.review-decisions.v1",
                                        "decisions": decisions}))
            with self.assertRaisesRegex(ValueError, "duplicate_review_decision"):
                validate_decisions(packet, path)


if __name__ == "__main__":
    unittest.main()
