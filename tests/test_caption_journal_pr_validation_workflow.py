from pathlib import Path
import unittest


class JournalPRValidationWorkflowTests(unittest.TestCase):
    def test_workflow_is_manual_and_read_only(self):
        source = Path(".github/workflows/astra-caption-journal-pr-validate.yml").read_text()
        self.assertIn("workflow_dispatch:", source)
        self.assertIn("contents: read", source)
        self.assertIn("pull-requests: read", source)
        self.assertNotIn("contents: write", source)
        self.assertNotIn("pull-requests: write", source)
        self.assertNotIn("ASTRA_CAPTION_LANE_EXECUTE", source)
        self.assertIn("pulls.listFiles", source)
        self.assertIn("validate_journal_pr_change", source)
        self.assertIn("actions/upload-artifact@v4", source)

    def test_workflow_binds_exact_base_head_and_changed_paths(self):
        source = Path(".github/workflows/astra-caption-journal-pr-validate.yml").read_text()
        self.assertIn("pr.base.sha !== expectedBaseSha", source)
        self.assertIn("pr.head.sha", source)
        self.assertIn("head_ref: pr.head.ref", source)
        self.assertIn("changed_paths: changedPaths", source)
        self.assertIn("base_journal: JSON.parse(baseJournal)", source)
        self.assertIn("proposed_journal: JSON.parse(proposedJournal)", source)


if __name__ == "__main__":
    unittest.main()
