from pathlib import Path
import unittest


WORKFLOW = Path(".github/workflows/astra-caption-serial-journal-resume.yml").read_text()


class CaptionSerialJournalResumeWorkflowTests(unittest.TestCase):
    def test_manual_only_read_only_dry_run(self):
        self.assertIn("workflow_dispatch:", WORKFLOW)
        self.assertNotIn("workflow_run:", WORKFLOW)
        self.assertIn("actions: read", WORKFLOW)
        self.assertIn("contents: read", WORKFLOW)
        self.assertNotIn("contents: write", WORKFLOW)
        self.assertNotIn("actions: write", WORKFLOW)
        self.assertIn("execution_mode", WORKFLOW)
        self.assertIn('"dry_run"', WORKFLOW)

    def test_uses_github_api_provenance_and_exact_artifact_id(self):
        self.assertIn("actions/runs/{run_id}", WORKFLOW)
        self.assertIn("actions/workflows/{run['workflow_id']}", WORKFLOW)
        self.assertIn("actions/runs/{run_id}/artifacts", WORKFLOW)
        self.assertIn("actions/artifacts/{artifact_id}/zip", WORKFLOW)
        self.assertIn("artifact.get(\"expired\") is not False", WORKFLOW)
        self.assertIn("artifact.get(\"digest\")", WORKFLOW)

    def test_checks_archive_and_journal_without_publisher_or_youtube(self):
        self.assertIn("validate_artifact_zip", WORKFLOW)
        self.assertIn("validate_handoff", WORKFLOW)
        self.assertIn("upload_called", WORKFLOW)
        self.assertNotIn("caption_lane_single_upload", WORKFLOW)
        self.assertNotIn("youtube", WORKFLOW.lower())
        self.assertNotIn("--execute", WORKFLOW)


if __name__ == "__main__":
    unittest.main()
