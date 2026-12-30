from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/astra-caption-nine-lane-coordinator.yml").read_text()


class CaptionNineLaneCoordinatorWorkflowTests(unittest.TestCase):
    def test_workflow_is_manual_dry_run_only(self):
        self.assertIn("workflow_dispatch:", WORKFLOW)
        self.assertIn("manifest_json:", WORKFLOW)
        self.assertIn("execution_mode", WORKFLOW)
        self.assertNotIn("workflow_run:", WORKFLOW)
        self.assertNotIn("--execute", WORKFLOW)
        self.assertNotIn("YOUTUBE_REFRESH_TOKEN", WORKFLOW)
        self.assertIn('"upload_called":False', WORKFLOW)

    def test_dry_run_requires_read_only_github_journal_readback_first(self):
        readback = WORKFLOW.index("Verify durable serial journal branch before batch validation")
        source_runs = WORKFLOW.index("Verify source run identities and download all nine artifacts")
        self.assertLess(readback, source_runs)
        self.assertIn("GH_TOKEN: ${{ github.token }}", WORKFLOW)
        self.assertIn("caption_lane_github_journal_check", WORKFLOW)
        self.assertIn("journal-readback.json", WORKFLOW)
        self.assertIn("contents: read", WORKFLOW)
        self.assertNotIn("contents: write", WORKFLOW)

    def test_validates_all_nine_source_run_identities_before_download(self):
        identity = WORKFLOW.index("Verify source run identities and download all nine artifacts")
        verification = WORKFLOW.index("Verify every signed bundle in dry-run mode")
        self.assertLess(identity, verification)
        self.assertIn(".github/workflows/astra-caption-release-bundle.yml", WORKFLOW)
        self.assertIn('run.get("conclusion") != "success"', WORKFLOW)
        self.assertIn('run.get("head_branch") != "main"', WORKFLOW)

    def test_source_release_workflow_is_resolved_by_exact_path(self):
        self.assertIn("actions/workflows/astra-caption-release-bundle.yml", WORKFLOW)
        self.assertIn("release_workflow_id = release_workflow[\"id\"]", WORKFLOW)
        self.assertIn("run.get(\"workflow_id\") != release_workflow_id", WORKFLOW)
        self.assertNotIn("actions/workflows\",\"--paginate", WORKFLOW)

    def test_all_nine_preflight_snapshots_must_match_current_durable_state(self):
        self.assertIn("Require all nine fresh-preflight snapshots to match current durable state", WORKFLOW)
        self.assertIn('git fetch --no-tags origin astra-state', WORKFLOW)
        self.assertIn("validate_shared_state_snapshot", WORKFLOW)
        self.assertIn("caption_lane_batch_state", WORKFLOW)
        self.assertIn("state-snapshot-verification.json", WORKFLOW)

    def test_each_bundle_lane_is_bound_to_manifest_and_full_signed_verifier(self):
        self.assertIn('candidate.get("content_type") != lane', WORKFLOW)
        self.assertIn("astra_v2.caption_lane_single_upload", WORKFLOW)
        self.assertIn("--publish-public-key", WORKFLOW)
        self.assertIn("--release-public-key", WORKFLOW)
        self.assertIn("--independent-public-key", WORKFLOW)
        self.assertIn("--editorial-public-key", WORKFLOW)
        self.assertIn("--qa-public-key", WORKFLOW)
        self.assertIn("--production-public-key", WORKFLOW)
        self.assertIn("--platform-public-key", WORKFLOW)
        self.assertIn("verified_count", WORKFLOW)

    def test_serial_jit_binding_is_mandatory_for_every_lane(self):
        self.assertIn("--require-serial-jit-gate", WORKFLOW)
        self.assertIn("require_serial_jit_gate", (
            ROOT / "astra_v2/caption_lane_single_upload.py"
        ).read_text())
        self.assertIn("require_serial_jit_gate=require_serial_jit_gate", (
            ROOT / "astra_v2/caption_lane_single_upload.py"
        ).read_text())

    def test_coordinator_plans_one_next_item_from_verified_journal_snapshot(self):
        readback = WORKFLOW.index("Verify durable serial journal branch before batch validation")
        planner = WORKFLOW.index("Plan next serial journal acceptance without writing")
        journal_artifact = WORKFLOW.index("Preserve verified serial journal snapshot artifact")
        self.assertLess(readback, planner)
        self.assertLess(planner, journal_artifact)
        self.assertIn('readback["journal"]', WORKFLOW)
        self.assertIn("plan_next_batch_item", WORKFLOW)
        self.assertIn('candidate.get("candidate_id")', WORKFLOW)
        self.assertIn("serial-next-item-plan.json", WORKFLOW)
        self.assertIn("write_performed", WORKFLOW)
        self.assertIn("execution_mode", WORKFLOW)
        self.assertNotIn("ASTRA_SERIAL_JOURNAL_WRITE", WORKFLOW)

    def test_builds_review_only_journal_pr_proposal_artifact_without_writes(self):
        proposal = WORKFLOW.index("Build review-only journal proposal artifact without writing")
        preserved = WORKFLOW.index("Preserve review-only journal proposal artifact")
        journal_snapshot = WORKFLOW.index("Preserve verified serial journal snapshot artifact")
        self.assertLess(proposal, preserved)
        self.assertLess(proposal, journal_snapshot)
        self.assertIn("build_journal_pr_proposal", WORKFLOW)
        self.assertIn('expected_base_sha=readback["ref_sha"]', WORKFLOW)
        self.assertIn('plan.get("status") != "next_item_acceptance_planned"', WORKFLOW)
        self.assertIn('"pull_request_created":False', WORKFLOW)
        self.assertIn('"write_performed":False', WORKFLOW)
        self.assertIn("astra-caption-journal-pr-proposal-${{ github.run_id }}", WORKFLOW)
        self.assertIn("contents: read", WORKFLOW)
        self.assertNotIn("pull-requests: write", WORKFLOW)

    def test_serial_journal_artifact_is_created_with_valid_json_newline(self):
        self.assertIn("Preserve verified serial journal snapshot artifact", WORKFLOW)
        self.assertIn("validate_serial_journal(journal)", WORKFLOW)
        self.assertIn('readback.get("journal")', WORKFLOW)
        self.assertIn("canonical_journal_digest(journal)", WORKFLOW)
        self.assertIn("astra-caption-serial-journal-${{ github.run_id }}", WORKFLOW)
        self.assertIn("json.dumps(journal,sort_keys=True,indent=2)+chr(10)", WORKFLOW)
        self.assertIn("json.dumps(result,sort_keys=True,indent=2)+chr(10)", WORKFLOW)

    def test_uses_shared_lock_with_single_item_publisher(self):
        self.assertIn("group: astra-shared-state-writer", WORKFLOW)
        publisher = (ROOT / ".github/workflows/astra-caption-lane-publish.yml").read_text()
        self.assertIn("group: astra-shared-state-writer", publisher)

    def test_preserves_evidence_even_on_failure(self):
        self.assertIn("if: always()", WORKFLOW)
        self.assertIn("astra-caption-nine-lane-dry-run-", WORKFLOW)


if __name__ == "__main__":
    unittest.main()
