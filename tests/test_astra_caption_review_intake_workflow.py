from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/astra-caption-review-intake.yml").read_text()


class CaptionReviewIntakeWorkflowTests(unittest.TestCase):
    def test_runs_for_completed_main_repository_batches_including_partial_failures(self):
        self.assertIn('workflow_run:', WORKFLOW)
        self.assertIn('workflows: ["ASTRA Parallel Caption Shorts Batch"]', WORKFLOW)
        self.assertIn("types: [completed]", WORKFLOW)
        self.assertNotIn("github.event.workflow_run.conclusion == 'success'", WORKFLOW)
        self.assertIn("github.event.workflow_run.head_branch == 'main'", WORKFLOW)
        self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository", WORKFLOW)

    def test_downloads_exact_run_artifacts_and_emits_review_only_index(self):
        self.assertIn('SOURCE_RUN_ID: ${{ github.event.workflow_run.id }}', WORKFLOW)
        self.assertIn("actions/runs/$SOURCE_RUN_ID/artifacts", WORKFLOW)
        self.assertIn('--name "$artifact"', WORKFLOW)
        self.assertIn('"$artifact" --dir "review-artifacts/$artifact"', WORKFLOW)
        self.assertIn("tools.astra_caption_review_intake", WORKFLOW)
        self.assertIn("astra-caption-review-intake-${{ github.event.workflow_run.id }}", WORKFLOW)

    def test_has_no_publishing_permissions_or_secrets(self):
        self.assertIn("actions: read", WORKFLOW)
        self.assertIn("contents: read", WORKFLOW)
        self.assertNotIn("contents: write", WORKFLOW)
        self.assertNotIn("YOUTUBE", WORKFLOW)
        self.assertNotIn("workflow_dispatch:", WORKFLOW)
        self.assertNotIn("production_ready: true", WORKFLOW)


if __name__ == "__main__":
    unittest.main()
