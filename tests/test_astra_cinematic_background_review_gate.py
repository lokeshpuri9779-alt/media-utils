import json
import tempfile
import unittest
from pathlib import Path

from tools.astra_cinematic_background_review_gate import build_gate


class CinematicBackgroundReviewGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.intake = self.root / "intake.json"
        self.ledger = self.root / "ledger.json"
        assets = []
        records = []
        for index, scene in enumerate(("observatory", "observatory", "city", "underwater")):
            asset_id = f"asset-{index}"
            digest = str(index) * 64
            assets.append({
                "asset_id": asset_id, "sha256": digest, "scene": scene,
                "path": f"art/shorts/backgrounds/{asset_id}.png",
                "license": "CC0-1.0", "technical_validation": "passed",
                "editorial_status": "pending_review", "approval_changed": False,
                "render_authorized": False, "publication_authorized": False,
            })
            records.append({
                "asset_id": asset_id, "sha256": digest, "scene": scene,
                "review_status": "human_approved", "reviewer": "reviewer",
                "production_approval_changed": False, "render_authorized": False,
                "publication_authorized": False,
            })
        self.intake.write_text(json.dumps({
            "schema": "astra.cinematic-background-intake-report.v1",
            "candidate_count": len(assets),
            "scene_counts": {"city": 1, "desert": 0, "observatory": 2, "underwater": 1},
            "assets": assets, "approval_changed": False,
            "render_authorized": False, "publication_authorized": False,
        }))
        self.ledger.write_text(json.dumps({
            "schema": "astra.cinematic-background-human-review.v1",
            "records": records, "record_count": len(records),
            "production_manifest_modified": False,
            "production_approval_changed": False, "render_authorized": False,
            "publication_authorized": False, "human_review_recorded": True,
        }))

    def tearDown(self):
        self.temp.cleanup()

    def test_scene_matched_approvals_make_audit_eligible_not_render_authorized(self):
        result = build_gate(self.intake, self.ledger)
        self.assertTrue(result["audit_eligible"])
        self.assertTrue(result["scene_requirements_met"])
        self.assertFalse(result["render_authorized"])
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["production_manifest_modified"])

    def test_missing_underwater_approval_blocks_audit_eligibility(self):
        ledger = json.loads(self.ledger.read_text())
        ledger["records"] = [x for x in ledger["records"] if x["scene"] != "underwater"]
        ledger["record_count"] = len(ledger["records"])
        self.ledger.write_text(json.dumps(ledger))
        result = build_gate(self.intake, self.ledger)
        self.assertFalse(result["audit_eligible"])
        self.assertEqual(result["missing_scene_counts"], {"underwater": 1})

    def test_hash_mismatch_fails_closed(self):
        ledger = json.loads(self.ledger.read_text())
        ledger["records"][0]["sha256"] = "f" * 64
        self.ledger.write_text(json.dumps(ledger))
        with self.assertRaisesRegex(ValueError, "ledger_asset_hash_not_in_intake"):
            build_gate(self.intake, self.ledger)

    def test_tampered_intake_candidate_count_fails_closed(self):
        intake = json.loads(self.intake.read_text())
        intake["candidate_count"] += 1
        self.intake.write_text(json.dumps(intake))
        with self.assertRaisesRegex(ValueError, "intake_candidate_count_mismatch"):
            build_gate(self.intake, self.ledger)

    def test_tampered_intake_scene_counts_fail_closed(self):
        intake = json.loads(self.intake.read_text())
        intake["scene_counts"]["underwater"] = 0
        self.intake.write_text(json.dumps(intake))
        with self.assertRaisesRegex(ValueError, "intake_scene_counts_mismatch"):
            build_gate(self.intake, self.ledger)

    def test_tampered_ledger_record_count_fails_closed(self):
        ledger = json.loads(self.ledger.read_text())
        ledger["record_count"] -= 1
        self.ledger.write_text(json.dumps(ledger))
        with self.assertRaisesRegex(ValueError, "ledger_record_count_mismatch"):
            build_gate(self.intake, self.ledger)


if __name__ == "__main__":
    unittest.main()
