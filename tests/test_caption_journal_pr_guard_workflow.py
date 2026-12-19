from pathlib import Path
import unittest


class JournalPRGuardWorkflowTests(unittest.TestCase):
    def test_guard_is_pull_request_triggered_and_read_only(self):
        source = Path(".github/workflows/astra-caption-journal-pr-guard.yml").read_text()
        self.assertIn("pull_request:", source)
        self.assertIn("astra-caption-journal", source)
        self.assertIn("contents: read", source)
        self.assertIn("pull-requests: read", source)
        self.assertNotIn("contents: write", source)
        self.assertNotIn("pull-requests: write", source)
        self.assertNotIn("ASTRA_CAPTION_LANE_EXECUTE", source)
        self.assertIn("pulls.listFiles", source)
        self.assertIn("validate_journal_pr_change", source)
        self.assertIn("actions/upload-artifact@v4", source)

    def test_guard_checks_proposal_base_and_exact_head_content(self):
        source = Path(".github/workflows/astra-caption-journal-pr-guard.yml").read_text()
        self.assertIn("Expected base commit:", source)
        self.assertIn("live.base.sha !== expectedBaseSha", source)
        self.assertIn("live.head.sha", source)
        self.assertIn("head_ref: live.head.ref", source)
        self.assertIn("changed_paths: changedPaths", source)
        self.assertIn('sort_keys=True) + "\\n"', source)


if __name__ == "__main__":
    unittest.main()
