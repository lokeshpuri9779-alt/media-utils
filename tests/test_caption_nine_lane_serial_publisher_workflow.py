from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/astra-caption-nine-lane-publish.yml").read_text()
SINGLE = (ROOT / ".github/workflows/astra-caption-lane-publish.yml").read_text()


class CaptionNineLaneSerialPublisherTests(unittest.TestCase):
    def test_nine_lane_workflow_is_strictly_dry_run_only(self):
        self.assertIn("dry_run_only", WORKFLOW)
        self.assertNotIn("PUBLISH_ALL_NINE_PUBLIC_SHORTS", WORKFLOW)
        self.assertIn('GITHUB_REF" = "refs/heads/main"', WORKFLOW)
        self.assertIn('MODE" = "dry_run_only"', WORKFLOW)
        self.assertIn("cannot dispatch publishers or upload Shorts", WORKFLOW)
        self.assertNotIn("gh workflow run", WORKFLOW)
        self.assertNotIn("actions: write", WORKFLOW)

    def test_exact_nine_release_runs_and_artifacts_are_verified(self):
        self.assertIn("validate_manifest", WORKFLOW)
        self.assertIn("astra-caption-release-bundle.yml", WORKFLOW)
        self.assertIn('run.get("conclusion") != "success"', WORKFLOW)
        self.assertIn("expired", WORKFLOW)
        self.assertIn("Dry-run validation passed for all nine", WORKFLOW)

    def test_existing_single_item_publisher_is_not_disabled(self):
        self.assertIn("publish_one_public_short", SINGLE)
        self.assertIn("environment: astra-caption-publication", SINGLE)
        self.assertIn("ASTRA_CAPTION_LANE_EXECUTE", SINGLE)
        self.assertIn("caption_lane_attempt_ledger", SINGLE)
        self.assertIn("ASTRA_CAPTION_PUBLISH_PUBLIC_KEY", SINGLE)
        self.assertIn("caption_lane_state_reconcile", SINGLE)
        self.assertIn("run-name: ASTRA caption publisher /", SINGLE)
        self.assertIn("inputs.dispatch_key", SINGLE)

    def test_operator_handoff_requires_fresh_evidence_after_each_reconciliation(self):
        runbook = (ROOT / "docs/CAPTION_LANE_SERIAL_PUBLISH_RUNBOOK.md").read_text()
        self.assertIn("55 seconds", runbook)
        self.assertIn("git rev-parse origin/astra-state", runbook)
        self.assertIn("Only after reconciliation is confirmed", runbook)
        self.assertIn("private keys into GitHub", runbook)
        self.assertIn("ASTRA_CAPTION_LANE_EXECUTE=1", runbook)
        self.assertIn("The one-item publisher remains enabled", runbook)
        self.assertIn("Never move to the next lane", runbook)


if __name__ == "__main__":
    unittest.main()
