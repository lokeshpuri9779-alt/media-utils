import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tools.audit_astra_visual_pack import inspect_pack, run


class AuditAstraVisualPackTests(unittest.TestCase):
    def _make_pack(self, root: Path):
        art = root / "art"
        art.mkdir()
        entries = []
        for index, scene in enumerate(("forest", "forest", "city")):
            rel = f"art/{scene}-{index}.png"
            path = root / rel
            Image.new("RGB", (90, 160), (index * 40, 20, 60)).save(path)
            entries.append({
                "id": f"shorts-{scene}-{index}",
                "path": rel,
                "kind": "background",
                "tags": [scene, "background", "shorts"],
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            })
        (art / "manifest.json").write_text(
            json.dumps({"assets": entries}), encoding="utf-8"
        )

    def test_integrity_and_pending_status_are_reported_without_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._make_pack(root)
            rows, report = inspect_pack(root)
            self.assertEqual(report["manifest_assets"], 3)
            self.assertEqual(report["readable_assets"], 3)
            self.assertEqual(report["integrity_errors"], 0)
            self.assertTrue(all(row["hash_ok"] for row in rows))
            self.assertTrue(all(row["status"] == "pending_review" for row in rows))
            self.assertTrue(all(row["approved_for_publication"] is False for row in rows))
            self.assertFalse(report["approved_for_publication"])

    def test_hash_mismatch_fails_integrity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._make_pack(root)
            manifest_path = root / "art" / "manifest.json"
            data = json.loads(manifest_path.read_text())
            data["assets"][0]["sha256"] = "0" * 64
            manifest_path.write_text(json.dumps(data))
            _, report = inspect_pack(root)
            self.assertEqual(report["hash_mismatches_or_missing_hashes"], 1)
            self.assertEqual(report["integrity_errors"], 1)

    def test_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._make_pack(root)
            manifest_path = root / "art" / "manifest.json"
            data = json.loads(manifest_path.read_text())
            data["assets"][0]["path"] = "../../outside.png"
            manifest_path.write_text(json.dumps(data))
            _, report = inspect_pack(root)
            self.assertEqual(report["path_violations"], 1)
            self.assertEqual(report["integrity_errors"], 1)

    def test_duplicate_asset_ids_are_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._make_pack(root)
            manifest_path = root / "art" / "manifest.json"
            data = json.loads(manifest_path.read_text())
            data["assets"][1]["id"] = data["assets"][0]["id"]
            manifest_path.write_text(json.dumps(data))
            _, report = inspect_pack(root)
            self.assertEqual(report["duplicate_ids"], 1)
            self.assertEqual(report["integrity_errors"], 1)

    def test_review_exports_contact_sheet_csv_and_json(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._make_pack(root)
            output = root / "review"
            report = run(root, output, per_scene=2)
            self.assertEqual(report["integrity_errors"], 0)
            self.assertTrue((output / "contact-sheet.jpg").is_file())
            self.assertTrue((output / "shortlist.csv").is_file())
            self.assertTrue((output / "audit-report.json").is_file())


if __name__ == "__main__":
    unittest.main()
