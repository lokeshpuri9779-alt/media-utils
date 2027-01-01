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
    def test_loki_policy_has_no_minimum_and_inclusive_60_second_ceiling(self):
        self.assertIn("loki_short_max_60_v1", RUNTIME)
        self.assertTrue("There is no minimum duration" in RUNTIME or "There is no minimum runtime" in RUNTIME)
        self.assertIn("exactly 60.000 seconds is valid", RUNTIME)
        self.assertTrue("any runtime above 60 seconds is invalid" in RUNTIME or "anything above 60 seconds is invalid" in RUNTIME)
        self.assertNotIn("runtime strictly shorter than 60 seconds", RUNTIME)
        self.assertNotIn("exactly 60.000 seconds is invalid", RUNTIME)
        self.assertIn("publisher_any_duration_v1", RUNTIME)
        self.assertIn("--duration-profile loki_short_max_60_v1", BATCH)
        self.assertNotIn("All production Shorts must finish", RUNTIME)

    def test_release_docs_do_not_claim_bundle_auto_publishes(self):
        self.assertIn("does **not** trigger publication", RELEASE)
        self.assertIn("manual, dry-run validation workflow", RELEASE)
        self.assertIn("workflow_dispatch:", RELEASE_WORKFLOW)
        self.assertNotIn("workflow_run:", RELEASE_WORKFLOW)
        self.assertIn("workflow_dispatch:", COORDINATOR)

    def test_documented_batch_schedule_and_parallelism_match_workflow(self):
        # Planned rotation (owner decision 2027-01-01): 3 starts/day,
        # 3 planned lanes each, money/trending retired from rotation.
        for cron in ('cron: "30 1 * * *"', 'cron: "30 7 * * *"',
                     'cron: "30 10 * * *"'):
            self.assertIn(cron, BATCH)
        self.assertIn("Select planned rotation lanes", BATCH)
        self.assertIn("nine_lane_planner matrix", BATCH)
        self.assertIn("max-parallel: 3", BATCH)
        self.assertNotIn('"lane":"money_business"', BATCH)
        self.assertNotIn('"lane":"trending_topics"', BATCH)
        self.assertIn("astra-caption-production-${{ matrix.lane }}", BATCH)
        self.assertIn("astra-shared-state-writer", BATCH)
        self.assertIn("3 scheduled batch starts per day", QUICKSTART)
        self.assertIn("planned rotation", QUICKSTART)
        self.assertIn("3 scheduled batch starts per day", RELEASE)
        self.assertIn("nine", RELEASE)
        self.assertIn("A cron entry is a requested trigger cadence", RELEASE)

    def test_docs_do_not_claim_current_branch_protection(self):
        self.assertIn("both `main` and", COORDINATOR_DESIGN)
        self.assertIn("currently unprotected", COORDINATOR_DESIGN)
        self.assertIn("required future precondition", COORDINATOR_DESIGN)

    def test_docs_do_not_assume_publication_environment_is_protected(self):
        self.assertIn("protection", RELEASE_OPERATIONS)
        self.assertIn("Workflow source alone does not establish", RELEASE_OPERATIONS)

    def test_trusted_queue_events_can_wake_publisher_only_behind_runtime_gates(self):
        step = PUBLISH.split("- name: Wake the verified publisher", 1)[1]
        condition = step.split("env:", 1)[0]
        self.assertIn("github.event_name == 'push' && github.ref == 'refs/heads/main'", condition)
        self.assertIn("github.event_name == 'schedule' && github.ref == 'refs/heads/main'", condition)
        self.assertIn("github.event_name == 'workflow_run'", condition)
        self.assertIn("github.event.workflow_run.event == 'schedule'", condition)
        self.assertIn("github.event.workflow_run.head_branch == 'main'", condition)
        self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository", condition)
        self.assertIn("vars.ASTRA_AUTOMATIC_PUBLISH_ENABLED == '1'", condition)
        self.assertIn("steps.active.outputs.dispatch == 'true'", condition)
        self.assertNotIn("workflow_dispatch", condition)
        self.assertIn("due-state, spacing, daily limit, and idle checks", PUBLISH)


if __name__ == "__main__":
    unittest.main()
