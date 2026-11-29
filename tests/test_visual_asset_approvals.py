"""Tests for explicit ASTRA visual asset review decisions."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.apply_visual_asset_approvals import apply_decisions


class VisualAssetApprovalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "art" / "shorts" / "backgrounds").mkdir(parents=True)
        self.asset = self.root / "art" / "shorts" / "backgrounds" / "forest.png"
        self.asset.write_bytes(b"reviewable-original-art")
        self.digest = hashlib.sha256(self.asset.read_bytes()).hexdigest()
        self.manifest = self.root / "art" / "manifest.json"
        self.manifest.write_text(json.dumps({"assets": [{
            "id": "shorts-forest-0001",
            "path": "art/shorts/backgrounds/forest.png",
            "sha256": self.digest, "kind": "background",
            "status": "pending_review"
        }]}))
        self.decisions = self.root / "decisions.json"
        self.ledger = self.root / "art" / "review-ledger.json"

    def tearDown(self):
        self.tmp.cleanup()

    def decision(self, **overrides):
        row = {
            "asset_id": "shorts-forest-0001", "sha256": self.digest,
            "reviewer": "human-reviewer", "reviewed_at": "2026-11-29T12:00:00Z",
            "decision": "approve",
            "note": "Reviewed scene identity, composition, visual clarity and suitability."
        }
        row.update(overrides)
        return row

    def run_decisions(self, rows):
        self.decisions.write_text(json.dumps({"decisions": rows}))
        return apply_decisions(self.manifest, self.decisions, self.ledger)

    def test_explicit_approval_updates_manifest_and_audit_ledger(self):
        result = self.run_decisions([self.decision()])
        manifest = json.loads(self.manifest.read_text())
        ledger = json.loads(self.ledger.read_text())
        self.assertEqual(result["approved"], 1)
        self.assertEqual(manifest["assets"][0]["status"], "approved")
        self.assertEqual(ledger["decisions"][0]["asset_id"], "shorts-forest-0001")

    def test_rejection_never_enters_approved_status(self):
        self.run_decisions([self.decision(decision="reject")])
        manifest = json.loads(self.manifest.read_text())
        self.assertEqual(manifest["assets"][0]["status"], "rejected")

    def test_hash_mismatch_fails_closed_without_mutation(self):
        with self.assertRaisesRegex(ValueError, "asset_hash_mismatch"):
            self.run_decisions([self.decision(sha256="0" * 64)])
        manifest = json.loads(self.manifest.read_text())
        self.assertEqual(manifest["assets"][0]["status"], "pending_review")
        self.assertFalse(self.ledger.exists())

    def test_missing_visual_review_note_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "specific_visual_review_note_required"):
            self.run_decisions([self.decision(note="looks fine")])
        self.assertFalse(self.ledger.exists())

    def test_naive_timestamp_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "review_timestamp_must_include_timezone"):
            self.run_decisions([self.decision(reviewed_at="2026-11-29T12:00:00")])

    def test_repeat_review_is_blocked(self):
        self.run_decisions([self.decision()])
        with self.assertRaisesRegex(ValueError, "asset_not_pending_review"):
            self.run_decisions([self.decision()])

    def test_batch_limit_is_enforced(self):
        rows = [self.decision(asset_id=f"missing-{i}") for i in range(51)]
        with self.assertRaisesRegex(ValueError, "review_batch_limit_exceeded"):
            self.run_decisions(rows)


if __name__ == "__main__":
    unittest.main()
