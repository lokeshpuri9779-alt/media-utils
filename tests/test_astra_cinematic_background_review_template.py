import json
import tempfile
import unittest
from pathlib import Path

from tools.astra_cinematic_background_review_template import export_template


class CinematicBackgroundReviewTemplateTests(unittest.TestCase):
    def test_exports_only_pending_assets_with_exact_hashes_and_blank_decisions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root / "manifest.json"
            output = root / "review/decisions-template.json"
            manifest.write_text(json.dumps({"assets": [
                {"id": "obs-1", "status": "pending_review", "sha256": "a" * 64},
                {"id": "city-approved", "status": "approved", "sha256": "b" * 64},
                {"id": "uw-legacy", "sha256": "c" * 64},
                {"id": "bad-hash", "sha256": "short"},
            ]}), encoding="utf-8")
            result = export_template(manifest, output)
            self.assertEqual(result["decision_count"], 2)
            self.assertEqual([x["asset_id"] for x in result["decisions"]],
                             ["obs-1", "uw-legacy"])
            self.assertTrue(all(x["decision"] == "" for x in result["decisions"]))
            self.assertTrue(all(len(x["sha256"]) == 64 for x in result["decisions"]))
            self.assertFalse(result["human_decisions_supplied"])
            self.assertFalse(result["render_authorized"])
            self.assertFalse(result["publication_authorized"])
            self.assertEqual(json.loads(output.read_text())["decision_count"], 2)

    def test_rejects_duplicate_pending_asset_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"assets": [
                {"id": "same", "sha256": "a" * 64},
                {"id": "same", "sha256": "b" * 64},
            ]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate_asset_id"):
                export_template(manifest, root / "template.json")


if __name__ == "__main__":
    unittest.main()
