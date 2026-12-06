"""Contract tests for the manual long-form visual approval workflow."""
from pathlib import Path
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]


class LongformReviewWorkflowTests(unittest.TestCase):
    def test_approval_workflow_is_manual_main_only_and_least_privilege(self):
        workflow = yaml.load(
            (ROOT / ".github/workflows/astra-longform-review-approval.yml").read_text(encoding="utf-8"),
            Loader=yaml.BaseLoader,
        )
        self.assertIn("workflow_dispatch", workflow["on"])
        self.assertEqual(workflow["permissions"], {"actions": "read", "contents": "write"})
        self.assertEqual(workflow["jobs"]["validate"]["if"], "github.ref == 'refs/heads/main'")
        self.assertEqual(
            workflow["concurrency"]["group"], "astra-longform-review-approval-registry"
        )
        names = [step.get("name", "") for step in workflow["jobs"]["validate"]["steps"]]
        self.assertIn("Verify source is a successful trusted main-branch preload", names)
        self.assertIn("Download original pending review artifact", names)
        self.assertIn("Persist validated approval receipt to dedicated registry branch", names)
        self.assertIn("Store validated review receipt for later publisher integration", names)

    def test_approval_inputs_are_not_interpolated_into_python_source(self):
        source = (ROOT / ".github/workflows/astra-longform-review-approval.yml").read_text(encoding="utf-8")
        self.assertNotIn('"source_run_id": "${{ inputs.source_run_id }}"', source)
        self.assertNotIn('"source_artifact_name": "${{ inputs.source_artifact_name }}"', source)
        self.assertIn('os.environ["SOURCE_RUN_ID"]', source)
        self.assertIn('os.environ["SOURCE_ARTIFACT_NAME"]', source)
        self.assertIn('os.environ["APPROVER"]', source)

    def test_longform_preload_uploads_metadata_separately_from_video_package(self):
        source = (ROOT / ".github/workflows/astra-v2-longform.yml").read_text(encoding="utf-8")
        self.assertIn("astra-longform-visual-review-${{ github.run_id }}-longform", source)
        self.assertIn("retention-days: 7", source)
        self.assertIn("name: astra-preloaded-${{ steps.render.outputs.content_id }}", source)
        worker = (ROOT / "astra_v2/preload_worker.py").read_text(encoding="utf-8")
        self.assertIn("include_render=False", worker)

    def test_publisher_requires_human_approval_for_long_form(self):
        source = (ROOT / ".github/workflows/astra-v2-publish.yml").read_text(encoding="utf-8")
        self.assertIn("ASTRA_REQUIRE_LONGFORM_VISUAL_APPROVAL: '1'", source)
        self.assertIn("ASTRA_LONG_ENABLED: '0'", source)


if __name__ == "__main__":
    unittest.main()
