from pathlib import Path
import unittest


class JournalPREvidenceWorkflowTests(unittest.TestCase):
    def test_manual_read_only_workflow_uses_narrow_permissions(self):
        source = Path(".github/workflows/astra-caption-journal-pr-evidence.yml").read_text()
        self.assertIn("workflow_dispatch:", source)
        self.assertIn("contents: read", source)
        self.assertIn("pull-requests: read", source)
        self.assertIn("checks: read", source)
        self.assertIn("getBranch({", source)
        self.assertIn("journalBranch.protected !== true", source)
        self.assertIn("branch_protection: journalBranch.protection || null", source)
        self.assertIn("branch_protected=payload[\"branch_protected\"]", source)
        self.assertIn("branch_protection=payload[\"branch_protection\"]", source)
        self.assertNotIn("administration: read", source)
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


    def test_branch_review_and_ci_policy_is_checked_before_receipt(self):
        source = Path("astra_v2/caption_lane_github_journal_evidence.py").read_text()
        self.assertIn("required_approving_review_count", source)
        self.assertIn("dismiss_stale_reviews", source)
        self.assertIn('checks.get("strict") is not True', source)
        self.assertIn('required_checks = set(contexts) | check_names', source)
        self.assertIn('"caption-contracts" not in required_checks', source)
        self.assertIn('item.get("context")', source)
        self.assertIn("validate_journal_branch_protection", source)


if __name__ == "__main__":
    unittest.main()
