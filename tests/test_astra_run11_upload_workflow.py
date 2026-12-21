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
        self.assertIn("permissions:" + chr(10) + "  contents: read" + chr(10) + "  actions: read", workflow)
        self.assertNotIn("push:", workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertNotIn("repository_dispatch:", workflow)


    def test_direct_upload_entrypoints_exist_only_in_retired_workflows(self):
        workflow_root = Path(".github/workflows")
        retired = {
            *LEGACY_UPLOAD_WORKFLOWS,
            ".github/workflows/astra-v2-publish.yml",
        }
        invocation_markers = (
            "python -m astra_v2.run",
            "python -m astra_v2.upload_run11_batch",
            "python -m astra_v2.upload_manual_caption_short",
            "python cloud_once.py",
            "python -m integrations.meta_youtube_upload",
            "python integrations/meta_youtube_upload.py",
        )
        workflow_files = (*workflow_root.glob("*.yml"), *workflow_root.glob("*.yaml"))
        for path in workflow_files:
            workflow = path.read_text(encoding="utf-8")
            if any(marker in workflow for marker in invocation_markers):
                self.assertIn(
                    path.as_posix(),
                    retired,
                    msg=f"Unretired workflow contains a direct upload entrypoint: {path}",
                )


if __name__ == "__main__":
    unittest.main()
