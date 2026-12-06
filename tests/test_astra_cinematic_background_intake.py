import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tools.astra_cinematic_background_intake import validate_candidate, validate_manifest


class CinematicBackgroundIntakeTests(unittest.TestCase):
    def _candidate(self, root, *, scene="observatory", size=(900, 1600), style="cinematic-photoreal"):
        folder = root / "art/shorts/backgrounds"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{scene}.png"
        Image.new("RGB", size, (30, 50, 70)).save(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        return {
            "id": f"bg-{scene}", "path": f"art/shorts/backgrounds/{scene}.png",
            "kind": "background", "format": "shorts", "scene": scene,
            "tags": [scene, "background", "shorts"], "style": style,
            "status": "pending_review", "license": "original",
            "source": "original:commissioned-artwork", "artist": "ASTRA art team",
            "sha256": digest,
        }

    def test_valid_candidate_stays_pending_and_unapproved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt = validate_candidate(root, self._candidate(root))
            self.assertEqual(receipt["technical_validation"], "passed")
            self.assertEqual(receipt["editorial_status"], "pending_review")
            self.assertFalse(receipt["approval_changed"])
            self.assertFalse(receipt["render_authorized"])
            self.assertFalse(receipt["publication_authorized"])

    def test_rejects_stylized_geometric_art(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = self._candidate(root, style="stylized-illustration")
            with self.assertRaisesRegex(ValueError, "non_cinematic_style"):
                validate_candidate(root, entry)

    def test_rejects_landscape_or_low_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = self._candidate(root, size=(1280, 720))
            with self.assertRaisesRegex(ValueError, "resolution_too_low|not_portrait_9_16"):
                validate_candidate(root, entry)

    def test_rejects_hash_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = self._candidate(root)
            entry["sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "sha256_mismatch"):
                validate_candidate(root, entry)

    def test_rejects_external_source_without_license_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = self._candidate(root)
            entry.update({
                "license": "CC-BY-4.0",
                "source": "https://upload.wikimedia.org/example.png",
                "artist": "Photographer",
                "attribution": "Photographer / Wikimedia Commons",
            })
            with self.assertRaisesRegex(ValueError, "source_provenance_missing"):
                validate_candidate(root, entry)

    def test_accepts_commons_source_only_with_matching_license_and_attribution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = self._candidate(root)
            entry.update({
                "license": "CC-BY-4.0",
                "source": "https://upload.wikimedia.org/example.png",
                "source_page": "https://commons.wikimedia.org/wiki/File:Example.png",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "artist": "Photographer",
                "attribution": "Photographer, CC BY 4.0, Wikimedia Commons",
            })
            receipt = validate_candidate(root, entry)
            self.assertEqual(receipt["license"], "CC-BY-4.0")
            self.assertEqual(receipt["attribution"], entry["attribution"])
            self.assertEqual(receipt["editorial_status"], "pending_review")

    def test_accepts_cc_by_sa_with_attribution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = self._candidate(root)
            entry.update({
                "license": "CC-BY-SA-4.0",
                "source": "https://upload.wikimedia.org/example.jpg",
                "source_page": "https://commons.wikimedia.org/wiki/File:Example.jpg",
                "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
                "artist": "Photographer",
                "attribution": "Photographer, CC BY-SA 4.0, Wikimedia Commons",
            })
            receipt = validate_candidate(root, entry)
            self.assertEqual(receipt["license"], "CC-BY-SA-4.0")
    def test_rejects_unsubstantiated_original_url_as_ownership(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = self._candidate(root)
            entry["source"] = "https://example.com/my-own-art.png"
            with self.assertRaisesRegex(ValueError, "source_provenance_missing"):
                validate_candidate(root, entry)

    def test_manifest_report_never_approves(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = self._candidate(root)
            manifest = root / "art/cinematic-background-intake.json"
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text(json.dumps({"assets": [entry]}), encoding="utf-8")
            report = validate_manifest(root, manifest)
            self.assertEqual(report["candidate_count"], 1)
            self.assertEqual(report["scene_counts"]["observatory"], 1)
            self.assertFalse(report["approval_changed"])
            self.assertFalse(report["render_authorized"])
            self.assertFalse(report["publication_authorized"])


if __name__ == "__main__":
    unittest.main()
