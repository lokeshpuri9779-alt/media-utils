import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tools.create_artwork_review_sheet import build_review_sheet


class ArtworkReviewSheetTests(unittest.TestCase):
    def _pack(self, root):
        art = root / "art"
        art.mkdir()
        path = art / "observatory.png"
        Image.new("RGB", (90, 160), "navy").save(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        (art / "manifest.json").write_text(json.dumps({"assets": [{
            "id": "observatory-01", "path": "art/observatory.png",
            "kind": "background", "tags": ["observatory", "background"],
            "sha256": digest, "status": "pending_review",
            "approved_for_publication": False,
        }]}), encoding="utf-8")

    def test_exports_hash_bound_pending_review_rows_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._pack(root)
            output = root / "review.csv"
            result = build_review_sheet(root, output)
            self.assertEqual(result, {
                "candidate_count": 1, "reviewed_count": 0,
                "approved_for_publication": 0,
            })
            with output.open(encoding="utf-8", newline="") as handle:
                row = next(csv.DictReader(handle))
            self.assertEqual(row["asset_id"], "observatory-01")
            self.assertEqual(row["scene"], "observatory")
            self.assertEqual(row["review_decision"], "pending")
            self.assertEqual(row["sha256"], hashlib.sha256(
                (root / "art/observatory.png").read_bytes()).hexdigest())

    def test_rejects_tampered_asset_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._pack(root)
            (root / "art/observatory.png").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                build_review_sheet(root, root / "review.csv")

    def test_rejects_approved_or_non_pending_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._pack(root)
            manifest_path = root / "art/manifest.json"
            manifest = json.loads(manifest_path.read_text())
            manifest["assets"][0]["approved_for_publication"] = True
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "pending-review"):
                build_review_sheet(root, root / "review.csv")


if __name__ == "__main__":
    unittest.main()
