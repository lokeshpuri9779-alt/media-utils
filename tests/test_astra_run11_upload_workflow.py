import unittest
from pathlib import Path


LEGACY_UPLOAD_WORKFLOWS = (
    ".github/workflows/astra-run11-upload.yml",
    ".github/workflows/astra-paper-bridge-publish.yml",
    ".github/workflows/astra-manual-caption-publish.yml",
    ".github/workflows/astra-whistling-window-publish.yml",
    ".github/workflows/media-check.yml",
)


class AstraLegacyUploadWorkflowTests(unittest.TestCase):
    def test_legacy_direct_upload_workflows_are_manual_only_and_disabled(self):
        for path in LEGACY_UPLOAD_WORKFLOWS:
            with self.subTest(path=path):
                workflow = Path(path).read_text(encoding="utf-8")
                self.assertIn("workflow_dispatch:", workflow)
                self.assertNotIn("push:", workflow)
                self.assertNotIn("schedule:", workflow)
                self.assertNotIn("repository_dispatch:", workflow)
                self.assertIn("if: false", workflow)
                self.assertIn("contents: read", workflow)
                self.assertIn("actions: read", workflow)
                self.assertNotIn("secrets.", workflow)
                self.assertNotIn("upload_manual_caption_short", workflow)
                self.assertNotIn("upload_run11_batch", workflow)
                self.assertNotIn("cloud_once.py", workflow)


    def test_legacy_v2_publisher_is_hard_disabled_and_read_only(self):
        workflow = Path(".github/workflows/astra-v2-publish.yml").read_text(encoding="utf-8")
        self.assertIn("on: workflow_dispatch", workflow)
        self.assertIn("if: false", workflow)
        self.assertIn("permissions:\\n  contents: read\\n  actions: read", workflow)
        self.assertNotIn("push:", workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertNotIn("repository_dispatch:", workflow)



if __name__ == "__main__":
    unittest.main()
