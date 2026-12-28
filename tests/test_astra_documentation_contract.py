from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = (ROOT / "docs/ASTRA_SHORTS_RUNTIME_POLICY.md").read_text(encoding="utf-8")
RELEASE = (ROOT / "docs/ASTRA_NINE_LANE_RELEASE_OPERATIONS.md").read_text(encoding="utf-8")
QUICKSTART = (ROOT / "astra_v2/CAPTION_ONLY_QUICKSTART.md").read_text(encoding="utf-8")
COORDINATOR_DESIGN = (ROOT / "docs/ASTRA_NINE_LANE_COORDINATOR_DESIGN.md").read_text(encoding="utf-8")
RELEASE_OPERATIONS = (ROOT / "docs/ASTRA_NINE_LANE_RELEASE_OPERATIONS.md").read_text(encoding="utf-8")
BATCH = (ROOT / ".github/workflows/astra-parallel-caption-batch.yml").read_text(encoding="utf-8")
PUBLISH = (ROOT / ".github/workflows/astra-v2-publish-queue-check.yml").read_text(encoding="utf-8")
RELEASE_WORKFLOW = (ROOT / ".github/workflows/astra-caption-release-bundle.yml").read_text(encoding="utf-8")
COORDINATOR = (ROOT / ".github/workflows/astra-caption-nine-lane-coordinator.yml").read_text(encoding="utf-8")


class AstraDocumentationContractTests(unittest.TestCase):
    def test_runtime_policy_does_not_impose_a_fixed_short_duration(self):
        self.assertIn("publisher_any_duration_v1", RUNTIME)
        self.assertIn("There is no universal 50–60 second target", RUNTIME)
        self.assertNotIn("All production Shorts must finish", RUNTIME)

    def test_release_docs_distinguish_single_item_handoff_from_serial_dry_run(self):
        self.assertIn("A successful sealed bundle can trigger the existing one-item publisher", RELEASE)
        self.assertIn("automatic **single-item handoff**", RELEASE)
        self.assertIn("nine-lane dry-run workflow", RELEASE)
        self.assertIn("it does not dispatch publishers", RELEASE)
        self.assertIn("workflow_dispatch:", RELEASE_WORKFLOW)
        self.assertNotIn("workflow_run:", RELEASE_WORKFLOW)
        self.assertIn("workflow_dispatch:", COORDINATOR)

    def test_documented_batch_schedule_and_parallelism_match_workflow(self):
        self.assertIn('cron: "2-59/5 * * * *"', BATCH)
        self.assertIn("Each run handles one lane", BATCH)
        self.assertIn("astra-caption-production-${{ matrix.lane }}", BATCH)
        self.assertIn("astra-caption-history", BATCH)
        self.assertIn("scheduled every five minutes", QUICKSTART)
        self.assertIn("one lane per run", QUICKSTART)
        self.assertIn('five-minute cron trigger (`2-59/5 * * * *`)', RELEASE)
        self.assertIn("Each workflow run selects exactly", RELEASE)
        self.assertIn("An offset five-minute cron is a requested trigger cadence", RELEASE)
        self.assertIn("Each workflow run selects exactly", RELEASE)

    def test_docs_do_not_claim_current_branch_protection(self):
        self.assertIn("both `main` and", COORDINATOR_DESIGN)
        self.assertIn("currently unprotected", COORDINATOR_DESIGN)
        self.assertIn("required future precondition", COORDINATOR_DESIGN)

    def test_docs_do_not_assume_publication_environment_is_protected(self):
        self.assertIn("protection", RELEASE_OPERATIONS)
        self.assertIn("Workflow source alone does not establish", RELEASE_OPERATIONS)

    def test_main_push_cannot_wake_production_publisher(self):
        step = PUBLISH.split("- name: Wake the verified publisher", 1)[1]
        condition = step.split("env:", 1)[0]
        self.assertIn("github.event_name == 'schedule'", condition)
        self.assertNotIn("github.event_name == 'push'", condition)
        self.assertNotIn("workflow_dispatch", condition)


if __name__ == "__main__":
    unittest.main()
