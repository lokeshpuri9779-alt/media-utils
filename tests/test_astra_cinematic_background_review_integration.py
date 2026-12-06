import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tools.astra_scene_background_review_packet import render_packet


class CinematicBackgroundReviewIntegrationTests(unittest.TestCase):
    def test_intake_report_is_attached_without_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            backgrounds = root / "art/shorts/backgrounds"
            backgrounds.mkdir(parents=True)
            asset = backgrounds / "observatory.png"
            Image.new("RGB", (900, 1600), (22, 44, 66)).save(asset)
            digest = hashlib.sha256(asset.read_bytes()).hexdigest()

            legacy_manifest = root / "art/manifest.json"
            legacy_manifest.write_text(json.dumps({"assets": [{
                "id": "legacy-observatory", "path": "art/shorts/backgrounds/observatory.png",
                "kind": "background", "tags": ["observatory"],
            }]}), encoding="utf-8")
            intake_manifest = root / "art/cinematic-background-intake.json"
            intake_manifest.write_text(json.dumps({"assets": [{
                "id": "cinematic-observatory",
                "path": "art/shorts/backgrounds/observatory.png",
                "kind": "background", "format": "shorts", "scene": "observatory",
                "tags": ["observatory"], "style": "cinematic-photoreal",
                "status": "pending_review", "license": "original",
                "source": "original:commissioned", "artist": "ASTRA art team",
                "sha256": digest,
            }]}), encoding="utf-8")

            output = root / "review"
            summary = render_packet(legacy_manifest, output, intake_manifest=intake_manifest)
            self.assertEqual(summary["cinematic_intake"]["candidate_count"], 1)
            self.assertFalse(summary["approval_changed"])
            self.assertFalse(summary["publication_authorized"])
            report = json.loads((output / "cinematic-background-intake-report.json").read_text())
            self.assertEqual(report["assets"][0]["editorial_status"], "pending_review")
            self.assertFalse(report["render_authorized"])
            self.assertFalse(report["publication_authorized"])


if __name__ == "__main__":
    unittest.main()
