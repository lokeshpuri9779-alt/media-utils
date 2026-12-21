from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
LEGACY_WORKFLOWS = (
    ".github/workflows/astra-manual-caption-publish.yml",
    ".github/workflows/astra-paper-bridge-publish.yml",
    ".github/workflows/astra-run11-upload.yml",
    ".github/workflows/astra-whistling-window-publish.yml",
    ".github/workflows/media-check.yml",
)


class LegacyPublisherRetirementTests(unittest.TestCase):
    def test_legacy_publishers_are_manual_only_and_hard_disabled(self):
        for filename in LEGACY_WORKFLOWS:
            with self.subTest(workflow=filename):
                workflow = (ROOT / filename).read_text(encoding="utf-8")
                self.assertTrue(
                    "workflow_dispatch:" in workflow or "on: workflow_dispatch" in workflow
                )
                self.assertNotIn("push:", workflow)
                self.assertNotIn("schedule:", workflow)
                self.assertNotIn("repository_dispatch:", workflow)
                self.assertIn("if: false", workflow)
                self.assertNotIn("secrets.YOUTUBE_", workflow)
                self.assertNotIn("upload_manual_caption_short", workflow)
                self.assertNotIn("upload_run11_batch", workflow)
                self.assertNotIn("cloud_once.py", workflow)


if __name__ == "__main__":
    unittest.main()
