import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.build_background_review_packet import build_review_packet, PNG_SIGNATURE, SCENES


class BackgroundReviewPacketTests(unittest.TestCase):
    def test_builds_evenly_sampled_hash_bound_review_zip_without_approval(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "art" / "shorts" / "backgrounds").mkdir(parents=True)
            rows = []
            for scene in SCENES:
                for index in range(12):
                    asset_id = f"shorts-{scene}-{index:04d}"
                    relative = f"art/shorts/backgrounds/{asset_id}.png"
                    data = PNG_SIGNATURE + f"{scene}-{index}".encode()
                    (root / relative).write_bytes(data)
                    rows.append({
                        "id": asset_id, "kind": "background", "format": "shorts",
                        "scene": scene, "status": "pending_review", "path": relative,
                        "sha256": hashlib.sha256(data).hexdigest(),
                        "source": "test source", "artist": "test artist", "license": "original",
                    })
            # A ready asset must never enter the review packet.
            rows.append({**rows[0], "id": "already-approved", "status": "approved"})
            manifest = root / "art" / "manifest.json"
            manifest.write_text(json.dumps({"assets": rows}), encoding="utf-8")
            output = root / "review.zip"
            repeat_output = root / "review-repeat.zip"

            result = build_review_packet(manifest, output)
            build_review_packet(manifest, repeat_output)
            self.assertEqual(output.read_bytes(), repeat_output.read_bytes())
            self.assertEqual(result["assets"], 18)
            with zipfile.ZipFile(output) as archive:
                shortlist = json.loads(archive.read("review-shortlist.json"))
                decisions = json.loads(archive.read("review-decisions.template.json"))
                self.assertEqual(shortlist["schema"], "astra.visual.asset.review-shortlist.v1")
                self.assertEqual(shortlist["status"], "pending_independent_human_review")
                self.assertFalse(shortlist["production_approved"])
                self.assertFalse(shortlist["publication_approved"])
                self.assertEqual(shortlist["asset_count"], 18)
                self.assertEqual(len(decisions["decisions"]), 18)
                for row in decisions["decisions"]:
                    self.assertEqual(row["sha256"], next(
                        asset["sha256"] for asset in shortlist["assets"]
                        if asset["id"] == row["asset_id"]))
                    self.assertEqual(row["decision"], "")
                    self.assertEqual(row["reviewer"], "")
                    self.assertEqual(row["reviewed_at"], "")
                    self.assertEqual(row["review_note"], "")
                for asset in shortlist["assets"]:
                    data = archive.read(asset["package_file"])
                    self.assertEqual(hashlib.sha256(data).hexdigest(), asset["sha256"])
                    self.assertEqual(asset["status"], "pending_review")
                for scene in SCENES:
                    ids = [a["id"] for a in shortlist["assets"] if a["scene"] == scene]
                    self.assertEqual(len(ids), 6)
                    self.assertEqual(ids, sorted(ids))

    def test_rejects_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "art" / "shorts").mkdir(parents=True)
            rows = []
            for scene in SCENES:
                for index in range(6):
                    asset_id = f"{scene}-{index}"
                    relative = f"art/shorts/{asset_id}.png"
                    (root / relative).write_bytes(PNG_SIGNATURE + b"image")
                    rows.append({"id": asset_id, "kind": "background", "format": "shorts",
                                 "scene": scene, "status": "pending_review", "path": relative,
                                 "sha256": "0" * 64})
            manifest = root / "art" / "manifest.json"
            manifest.write_text(json.dumps({"assets": rows}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "asset_hash_mismatch"):
                build_review_packet(manifest, root / "review.zip")

    def test_rejects_unsafe_asset_ids_and_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            art = root / "art"
            art.mkdir()
            outside = root / "outside.png"
            outside.write_bytes(PNG_SIGNATURE + b"image")
            manifest = art / "manifest.json"

            unsafe_id = {
                "id": "../escape", "kind": "background", "format": "shorts",
                "scene": "observatory", "status": "pending_review",
                "path": "outside.png",
                "sha256": hashlib.sha256(outside.read_bytes()).hexdigest(),
            }
            manifest.write_text(json.dumps({"assets": [unsafe_id]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid_asset_id"):
                build_review_packet(manifest, root / "unsafe-id.zip")

            unsafe_path = {
                **unsafe_id, "id": "safe-id", "path": "../outside.png",
            }
            manifest.write_text(json.dumps({"assets": [unsafe_path]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "asset_file_missing_or_unsafe"):
                build_review_packet(manifest, root / "unsafe-path.zip")

    def test_rejects_duplicate_pending_asset_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "art" / "shorts").mkdir(parents=True)
            data = PNG_SIGNATURE + b"image"
            source = root / "art" / "shorts" / "asset.png"
            source.write_bytes(data)
            row = {
                "id": "duplicate-id", "kind": "background", "format": "shorts",
                "scene": "observatory", "status": "pending_review",
                "path": "art/shorts/asset.png",
                "sha256": hashlib.sha256(data).hexdigest(),
            }
            manifest = root / "art" / "manifest.json"
            manifest.write_text(json.dumps({"assets": [row, row]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate_asset_id"):
                build_review_packet(manifest, root / "duplicate.zip")


if __name__ == "__main__":
    unittest.main()
