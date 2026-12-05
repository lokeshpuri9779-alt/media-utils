import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.validate_background_review_decisions import (
    MAX_ASSET_BYTES, MAX_PACKET_ENTRIES, validate_decisions, PNG_SIGNATURE,
)


class BackgroundReviewDecisionTests(unittest.TestCase):
    def _fixtures(self, root):
        assets = []
        decisions = []
        image_payloads = {}
        for index in range(3):
            asset_id = f"background-{index}"
            image_bytes = PNG_SIGNATURE + asset_id.encode()
            digest = hashlib.sha256(image_bytes).hexdigest()
            assets.append({
                "id": asset_id, "sha256": digest, "status": "pending_review",
                "package_file": f"assets/{asset_id}.png",
            })
            image_payloads[f"assets/{asset_id}.png"] = image_bytes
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
                "asset_count": len(assets), "assets": assets,
            }))
            for name, content in image_payloads.items():
                archive.writestr(name, content)
        decision_path = root / "decisions.json"
        decision_path.write_text(json.dumps({
            "schema": "astra.visual.asset.review-decisions.v1", "decisions": decisions,
        }), encoding="utf-8")
        return packet, decision_path, decisions

    def _rewrite_packet(self, packet, entries):
        with zipfile.ZipFile(packet, "w", compression=zipfile.ZIP_DEFLATED) as target:
            for name, content in entries.items():
                target.writestr(name, content)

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

    def test_tampered_image_bytes_rejected_even_when_review_hash_matches_shortlist(self):
        with tempfile.TemporaryDirectory() as temp:
            packet, path, _ = self._fixtures(Path(temp))
            with zipfile.ZipFile(packet, "r") as source:
                entries = {name: source.read(name) for name in source.namelist()}
            entries["assets/background-0.png"] = PNG_SIGNATURE + b"tampered"
            self._rewrite_packet(packet, entries)
            with self.assertRaisesRegex(ValueError, "review_packet_asset_hash_mismatch"):
                validate_decisions(packet, path)

    def test_missing_packaged_image_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            packet, path, _ = self._fixtures(Path(temp))
            with zipfile.ZipFile(packet, "r") as source:
                entries = {name: source.read(name) for name in source.namelist()
                           if name != "assets/background-0.png"}
            self._rewrite_packet(packet, entries)
            with self.assertRaisesRegex(ValueError, "review_packet_asset_missing"):
                validate_decisions(packet, path)

    def test_duplicate_archive_entry_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            packet, path, _ = self._fixtures(Path(temp))
            with zipfile.ZipFile(packet, "a") as archive:
                archive.writestr("review-shortlist.json", "{}")
            with self.assertRaisesRegex(ValueError, "duplicate_review_packet_entry"):
                validate_decisions(packet, path)

    def test_archive_entry_count_is_bounded(self):
        with tempfile.TemporaryDirectory() as temp:
            packet, path, _ = self._fixtures(Path(temp))
            with zipfile.ZipFile(packet, "a") as archive:
                for index in range(MAX_PACKET_ENTRIES):
                    archive.writestr(f"extra-{index}.txt", "x")
            with self.assertRaisesRegex(ValueError, "review_packet_entry_limit_exceeded"):
                validate_decisions(packet, path)

    def test_oversized_image_is_rejected_before_hash_read(self):
        with tempfile.TemporaryDirectory() as temp:
            packet, path, _ = self._fixtures(Path(temp))
            with zipfile.ZipFile(packet, "r") as source:
                entries = {name: source.read(name) for name in source.namelist()}
            entries["assets/background-0.png"] = PNG_SIGNATURE + (
                b"x" * (MAX_ASSET_BYTES + 1)
            )
            self._rewrite_packet(packet, entries)
            with self.assertRaisesRegex(ValueError, "review_packet_asset_size_limit_exceeded"):
                validate_decisions(packet, path)

    def test_empty_review_packet_cannot_create_a_validated_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            packet, path, _ = self._fixtures(Path(temp))
            with zipfile.ZipFile(packet, "r") as source:
                entries = {name: source.read(name) for name in source.namelist()}
            shortlist = json.loads(entries["review-shortlist.json"])
            shortlist["assets"] = []
            shortlist["asset_count"] = 0
            entries["review-shortlist.json"] = json.dumps(shortlist).encode()
            self._rewrite_packet(packet, entries)
            path.write_text(json.dumps({
                "schema": "astra.visual.asset.review-decisions.v1", "decisions": [],
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid_review_shortlist"):
                validate_decisions(packet, path)


if __name__ == "__main__":
    unittest.main()
