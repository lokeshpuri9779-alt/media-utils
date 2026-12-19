import unittest
from astra_v2.caption_lane_serial_journal import SCHEMA, append_journal_event
from astra_v2.caption_lane_serial_handoff import canonical_journal_digest
from astra_v2.caption_lane_github_journal_evidence import (
    verify_journal_pr_evidence, validate_journal_branch_protection,
)


def journal():
    return append_journal_event({"schema": SCHEMA, "initial_state_commit": "a" * 40, "events": []},
        event="item_accepted", lane="brain_puzzle", candidate_id="candidate-1")


def pr():
    return {"state": "closed", "merged": True, "base": "astra-caption-journal",
        "head": "astra-journal-proposal/123456789abc-1234567890abcdef",
        "head_sha": "b" * 40, "merge_commit_sha": "c" * 40,
        "author_login": "creator", "head_repo_full_name": "lokeshpuri9779-alt/media-utils"}


def reviews():
    return [{"state": "APPROVED", "user_login": "independent-reviewer", "commit_id": "b" * 40, "submitted_at": "2026-12-19T10:00:00Z"}]


def checks():
    return [{"name": "caption-contracts", "head_sha": "b" * 40, "conclusion": "success", "started_at": "2026-12-19T10:00:00Z"}]


def verify(**overrides):
    j = journal()
    args = dict(pull_request=pr(), reviews=reviews(), check_runs=checks(),
        post_merge_journal=j, expected_author_login="creator",
        expected_head_repo="lokeshpuri9779-alt/media-utils", expected_head_sha="b" * 40,
        expected_proposed_digest=canonical_journal_digest(j), observed_base_ref_sha="d" * 40,
        branch_protected=True, branch_protection={
            "allow_force_pushes": {"enabled": False},
            "allow_deletions": {"enabled": False},
            "required_pull_request_reviews": {
                "required_approving_review_count": 1, "dismiss_stale_reviews": True
            },
            "required_status_checks": {
                "strict": True, "contexts": ["caption-contracts"]
            },
        })
    args.update(overrides)
    return verify_journal_pr_evidence(**args)


class JournalPREvidenceTests(unittest.TestCase):
    def test_accepts_merged_pr_with_independent_approval_and_exact_ci(self):
        result = verify()
        self.assertTrue(result["review_and_ci_evidence_confirmed"])
        self.assertTrue(result["merge_confirmed"])
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])
        self.assertEqual(result["approved_reviewers"], ["independent-reviewer"])

    def test_rejects_missing_approval(self):
        with self.assertRaisesRegex(ValueError, "approval_missing"):
            verify(reviews=[])

    def test_rejects_self_approval(self):
        with self.assertRaisesRegex(ValueError, "approval_missing"):
            verify(reviews=[{"state": "APPROVED", "user_login": "creator", "commit_id": "b" * 40, "submitted_at": "2026-12-19T10:00:00Z"}])

    def test_rejects_bot_approval(self):
        with self.assertRaisesRegex(ValueError, "approval_missing"):
            verify(reviews=[{"state": "APPROVED", "user_login": "github-actions[bot]", "commit_id": "b" * 40, "submitted_at": "2026-12-19T10:00:00Z"}])

    def test_rejects_approval_for_old_commit(self):
        with self.assertRaisesRegex(ValueError, "approval_missing"):
            verify(reviews=[{"state": "APPROVED", "user_login": "reviewer", "commit_id": "e" * 40, "submitted_at": "2026-12-19T10:00:00Z"}])

    def test_latest_changes_requested_overrides_earlier_approval(self):
        records = [
            {"state": "APPROVED", "user_login": "independent-reviewer",
             "commit_id": "b" * 40, "submitted_at": "2026-12-19T10:00:00Z"},
            {"state": "CHANGES_REQUESTED", "user_login": "independent-reviewer",
             "commit_id": "b" * 40, "submitted_at": "2026-12-19T10:01:00Z"},
        ]
        with self.assertRaisesRegex(ValueError, "approval_missing"):
            verify(reviews=records)

    def test_rejects_ci_success_for_wrong_sha(self):
        with self.assertRaisesRegex(ValueError, "check_not_successful"):
            verify(check_runs=[{"name": "caption-contracts", "head_sha": "e" * 40, "conclusion": "success", "started_at": "2026-12-19T10:00:00Z"}])

    def test_latest_failed_rerun_overrides_older_success(self):
        runs = [
            {"name": "caption-contracts", "head_sha": "b" * 40,
             "conclusion": "success", "started_at": "2026-12-19T10:00:00Z"},
            {"name": "caption-contracts", "head_sha": "b" * 40,
             "conclusion": "failure", "started_at": "2026-12-19T10:01:00Z"},
        ]
        with self.assertRaisesRegex(ValueError, "check_not_successful"):
            verify(check_runs=runs)

    def test_rejects_failed_ci(self):
        with self.assertRaisesRegex(ValueError, "check_not_successful"):
            verify(check_runs=[{"name": "caption-contracts", "head_sha": "b" * 40, "conclusion": "failure", "started_at": "2026-12-19T10:00:00Z"}])

    def test_rejects_wrong_head_repository(self):
        snapshot = pr()
        snapshot["head_repo_full_name"] = "attacker/fork"
        with self.assertRaisesRegex(ValueError, "head_repository_mismatch"):
            verify(pull_request=snapshot)

    def test_rejects_wrong_author(self):
        snapshot = pr()
        snapshot["author_login"] = "other"
        with self.assertRaisesRegex(ValueError, "author_mismatch"):
            verify(pull_request=snapshot)


    def test_rejects_force_push_permission(self):
        with self.assertRaisesRegex(ValueError, "mutation_policy_weak"):
            validate_journal_branch_protection(True, {
                "allow_force_pushes": {"enabled": True},
                "allow_deletions": {"enabled": False},
                "required_pull_request_reviews": {
                    "required_approving_review_count": 1, "dismiss_stale_reviews": True
                },
                "required_status_checks": {"strict": True, "contexts": ["caption-contracts"]}
            })

    def test_rejects_branch_deletion_permission(self):
        with self.assertRaisesRegex(ValueError, "mutation_policy_weak"):
            validate_journal_branch_protection(True, {
                "allow_force_pushes": {"enabled": False},
                "allow_deletions": {"enabled": True},
                "required_pull_request_reviews": {
                    "required_approving_review_count": 1, "dismiss_stale_reviews": True
                },
                "required_status_checks": {"strict": True, "contexts": ["caption-contracts"]}
            })

    def test_rejects_unprotected_journal_branch(self):
        with self.assertRaisesRegex(ValueError, "protection_missing"):
            validate_journal_branch_protection(False, {})

    def test_rejects_missing_required_review_policy(self):
        with self.assertRaisesRegex(ValueError, "required_reviews_missing"):
            validate_journal_branch_protection(True, {
                "required_status_checks": {"strict": True, "contexts": ["caption-contracts"]}
            })

    def test_rejects_zero_required_approvals(self):
        with self.assertRaisesRegex(ValueError, "review_policy_weak"):
            validate_journal_branch_protection(True, {
                "allow_force_pushes": {"enabled": False},
            "allow_deletions": {"enabled": False},
            "required_pull_request_reviews": {
                    "required_approving_review_count": 0, "dismiss_stale_reviews": True
                },
                "required_status_checks": {"strict": True, "contexts": ["caption-contracts"]}
            })

    def test_rejects_stale_reviews_not_dismissed(self):
        with self.assertRaisesRegex(ValueError, "review_policy_weak"):
            validate_journal_branch_protection(True, {
                "allow_force_pushes": {"enabled": False},
            "allow_deletions": {"enabled": False},
            "required_pull_request_reviews": {
                    "required_approving_review_count": 1, "dismiss_stale_reviews": False
                },
                "required_status_checks": {"strict": True, "contexts": ["caption-contracts"]}
            })

    def test_rejects_non_strict_status_checks(self):
        with self.assertRaisesRegex(ValueError, "strict_status_checks_missing"):
            validate_journal_branch_protection(True, {
                "allow_force_pushes": {"enabled": False},
            "allow_deletions": {"enabled": False},
            "required_pull_request_reviews": {
                    "required_approving_review_count": 1, "dismiss_stale_reviews": True
                },
                "required_status_checks": {"strict": False, "contexts": ["caption-contracts"]}
            })

    def test_accepts_modern_required_status_check_objects(self):
        receipt = validate_journal_branch_protection(True, {
            "allow_force_pushes": {"enabled": False},
            "allow_deletions": {"enabled": False},
            "required_pull_request_reviews": {
                "required_approving_review_count": 1, "dismiss_stale_reviews": True
            },
            "required_status_checks": {
                "strict": True, "contexts": [],
                "checks": [{"context": "caption-contracts", "app_id": 123}]
            }
        })
        self.assertEqual(receipt["required_status_checks"], ["caption-contracts"])

    def test_rejects_malformed_modern_required_status_checks(self):
        with self.assertRaisesRegex(ValueError, "caption_contract_check_missing"):
            validate_journal_branch_protection(True, {
                "allow_force_pushes": {"enabled": False},
            "allow_deletions": {"enabled": False},
            "required_pull_request_reviews": {
                    "required_approving_review_count": 1, "dismiss_stale_reviews": True
                },
                "required_status_checks": {
                    "strict": True, "contexts": [],
                    "checks": [{"name": "caption-contracts"}]
                }
            })

    def test_rejects_missing_caption_contract_status_check(self):
        with self.assertRaisesRegex(ValueError, "caption_contract_check_missing"):
            validate_journal_branch_protection(True, {
                "allow_force_pushes": {"enabled": False},
            "allow_deletions": {"enabled": False},
            "required_pull_request_reviews": {
                    "required_approving_review_count": 1, "dismiss_stale_reviews": True
                },
                "required_status_checks": {"strict": True, "contexts": ["build"]}
            })


if __name__ == "__main__":
    unittest.main()
