import unittest
from pathlib import Path


class AstraRun11UploadWorkflowTests(unittest.TestCase):
    def test_legacy_eight_video_publisher_is_manual_only_and_hard_disabled(self):
        workflow = Path(".github/workflows/astra-run11-upload.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("push:", workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertNotIn("repository_dispatch:", workflow)
        self.assertIn("if: false", workflow)
        self.assertIn("contents: read", workflow)
        self.assertIn("actions: read", workflow)
        self.assertNotIn("secrets.", workflow)
        self.assertNotIn("upload_run11_batch", workflow)
        self.assertNotIn("youtube.upload", workflow.lower())


if __name__ == "__main__":
    unittest.main()
