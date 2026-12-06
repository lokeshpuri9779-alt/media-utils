"""Long-form approval registry trust and hash-binding tests."""
import unittest

from astra_v2.longform_approval import validate_longform_approval_receipt


class LongformApprovalTests(unittest.TestCase):
    def setUp(self):
        self.candidate = {
            "format": "long",
            "content_id": "episode-123",
            "sha256": "a" * 64,
        }
        self.receipt = {
            "schema_version": 1,
            "status": "validated_approval",
            "approved_for_publication": True,
            "source_run_id": "12345",
            "source_artifact_name": "astra-longform-visual-review-12345-0",
            "approved_by_github_actor": "lokeshpuri9779-alt",
            "approval_workflow_run_id": "67890",
            "content_id": "episode-123",
            "render_sha256": "a" * 64,
            "validation": {
                "pass": True, "status": "approved", "content_id": "episode-123",
                "render_sha256": "a" * 64, "reviewed_scene_count": 2,
                "expected_scene_count": 2,
            },
        }
        self.source_run = {
            "id": 12345, "name": "ASTRA V2 - Preload Approved Videos",
            "head_branch": "main", "conclusion": "success",
        }
        self.approval_run = {
            "id": 67890, "name": "ASTRA Long-form Review Approval",
            "event": "workflow_dispatch", "head_branch": "main",
            "conclusion": "success", "actor": {"login": "lokeshpuri9779-alt"},
        }

    def check(self, receipt=None, source=None, approval=None, candidate=None):
        return validate_longform_approval_receipt(
            candidate or self.candidate, self.receipt if receipt is None else receipt,
            self.source_run if source is None else source,
            self.approval_run if approval is None else approval,
        )

    def test_exact_candidate_and_successful_human_review_pass(self):
        self.assertIsNone(self.check())

    def test_wrong_render_hash_is_rejected(self):
        changed = dict(self.receipt, render_sha256="b" * 64)
        self.assertEqual(self.check(receipt=changed), "approval_render_hash_mismatch")

    def test_wrong_content_id_is_rejected(self):
        changed = dict(self.receipt, content_id="other-episode")
        self.assertEqual(self.check(receipt=changed), "approval_content_id_mismatch")

    def test_untrusted_source_run_is_rejected(self):
        source = dict(self.source_run, head_branch="pull/attacker")
        self.assertEqual(self.check(source=source), "source_preload_run_untrusted")

    def test_untrusted_approval_actor_is_rejected(self):
        approval = dict(self.approval_run, actor={"login": "different-user"})
        self.assertEqual(self.check(approval=approval), "approval_workflow_run_untrusted")

    def test_incomplete_scene_validation_is_rejected(self):
        changed = dict(self.receipt)
        changed["validation"] = dict(self.receipt["validation"], reviewed_scene_count=1)
        self.assertEqual(self.check(receipt=changed), "approval_validation_evidence_invalid")

    def test_pending_receipt_is_rejected(self):
        changed = dict(self.receipt, approved_for_publication=False)
        self.assertEqual(self.check(receipt=changed), "approval_receipt_not_validated")


if __name__ == "__main__":
    unittest.main()
