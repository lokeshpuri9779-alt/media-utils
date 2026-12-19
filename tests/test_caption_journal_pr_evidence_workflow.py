from pathlib import Path
import unittest


class JournalPREvidenceWorkflowTests(unittest.TestCase):
    def test_manual_read_only_workflow_uses_narrow_permissions(self):
        source = Path(".github/workflows/astra-caption-journal-pr-evidence.yml").read_text()
        self.assertIn("workflow_dispatch:", source)
        self.assertIn("contents: read", source)
        self.assertIn("pull-requests: read", source)
        self.assertIn("checks: read", source)
        self.assertIn("administration: read", source)
        self.assertIn("getBranchProtection", source)
        self.assertIn("dismiss_stale_reviews !== true", source)
        self.assertIn("statusPolicy.strict !== true", source)
        self.assertIn("allow_force_pushes?.enabled !== false", source)
        self.assertNotIn("contents: write", source)
        self.assertNotIn("pull-requests: write", source)
        self.assertNotIn("ASTRA_CAPTION_LANE_EXECUTE", source)
        self.assertIn("verify_journal_pr_evidence", source)
        self.assertIn("actions/upload-artifact@v4", source)

    def test_collector_binds_reviews_and_checks_to_expected_head(self):
        source = Path(".github/workflows/astra-caption-journal-pr-evidence.yml").read_text()
        self.assertIn("ref: expectedHeadSha", source)
        self.assertIn("commit_id: r.commit_id", source)
        self.assertIn("head_sha: c.head_sha", source)
        self.assertIn("started_at: c.started_at", source)
        self.assertIn("expected_author_login: expectedAuthorLogin", source)


if __name__ == "__main__":
    unittest.main()
