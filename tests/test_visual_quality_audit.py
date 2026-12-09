import tempfile
import unittest
from pathlib import Path

from PIL import Image

from astra_v2.visual_quality_audit import audit_directory, audit_image


class VisualQualityAuditTests(unittest.TestCase):
    def test_portrait_image_reports_caption_zones_without_approval(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "portrait.png"
            Image.new("RGB", (720, 1280), (40, 60, 80)).save(path)
            report = audit_image(path)
            self.assertEqual(report["dimension_status"], "ok")
            self.assertEqual(report["width"], 720)
            self.assertIn("top_18_percent", report["caption_zones"])
            self.assertIn("lower_28_percent", report["caption_zones"])

    def test_small_image_is_flagged(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "small.png"
            Image.new("RGB", (180, 320), "black").save(path)
            self.assertEqual(audit_image(path)["dimension_status"],
                             "below_short_form_minimum")

    def test_directory_report_is_review_only_and_ignores_other_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            Image.new("RGB", (360, 640), "navy").save(root / "scene.png")
            (root / "notes.txt").write_text("not an image")
            report = audit_directory(root)
            self.assertEqual(report["asset_count"], 1)
            self.assertFalse(report["approved_for_publication"])
            self.assertTrue(report["semantic_review_required"])


if __name__ == "__main__":
    unittest.main()
