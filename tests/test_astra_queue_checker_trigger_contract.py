from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/astra-v2-publish-queue-check.yml").read_text(
    encoding="utf-8"
)


class AstraQueueCheckerTriggerContractTests(unittest.TestCase):
    def test_main_push_is_opt_in_and_branch_scoped(self):
        triggers = WORKFLOW.split("on:", 1)[1].split("concurrency:", 1)[0]
        self.assertIn("push:", triggers)
        self.assertIn("- main", triggers)
        publisher_step = WORKFLOW.split("- name: Wake the verified publisher", 1)[1]
        condition = publisher_step.split("env:", 1)[0]
        self.assertIn("github.event_name == 'push'", condition)
        self.assertIn("github.ref == 'refs/heads/main'", condition)
        self.assertIn("vars.ASTRA_AUTOMATIC_PUBLISH_ENABLED == '1'", condition)

    def test_scheduled_main_tick_can_wake_verified_publisher(self):
        publisher_step = WORKFLOW.split("- name: Wake the verified publisher", 1)[1]
        condition = publisher_step.split("env:", 1)[0]
        self.assertIn("github.event_name == 'schedule'", condition)
        self.assertIn("github.ref == 'refs/heads/main'", condition)
        self.assertIn("vars.ASTRA_AUTOMATIC_PUBLISH_ENABLED == '1'", condition)

    def test_trusted_scheduled_workflows_provide_wake_fallbacks(self):
        triggers = WORKFLOW.split("on:", 1)[1].split("concurrency:", 1)[0]
        self.assertIn("ASTRA V2 - Publisher Health Watch", triggers)
        self.assertIn("ASTRA V2 - Pending Upload Status Poller", triggers)
        self.assertIn("ASTRA Parallel Caption Shorts Batch", triggers)
        publisher_step = WORKFLOW.split("- name: Wake the verified publisher", 1)[1]
        condition = publisher_step.split("env:", 1)[0]
        self.assertIn("github.event.workflow_run.event == 'schedule'", condition)
        self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository", condition)
        self.assertIn("github.event.workflow_run.name == 'ASTRA Parallel Caption Shorts Batch'", condition)
        self.assertIn("github.event.workflow_run.conclusion == 'failure'", condition)

    def test_manual_runs_and_non_main_workflows_cannot_dispatch_publisher(self):
        publisher_step = WORKFLOW.split("- name: Wake the verified publisher", 1)[1]
        condition = publisher_step.split("env:", 1)[0]
        self.assertNotIn("github.event_name == 'workflow_dispatch'", condition)
        self.assertIn("github.event.workflow_run.head_branch == 'main'", condition)


if __name__ == "__main__":
    unittest.main()
