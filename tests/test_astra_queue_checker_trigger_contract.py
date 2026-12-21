from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/astra-v2-publish-queue-check.yml").read_text(
    encoding="utf-8"
)


class AstraQueueCheckerTriggerContractTests(unittest.TestCase):
    def test_main_push_remains_validation_trigger_only(self):
        triggers = WORKFLOW.split("on:", 1)[1].split("concurrency:", 1)[0]
        self.assertIn("push:", triggers)
        self.assertIn("- main", triggers)

    def test_only_scheduled_main_tick_can_wake_verified_publisher(self):
        publisher_step = WORKFLOW.split("- name: Wake the verified publisher", 1)[1]
        condition = publisher_step.split("env:", 1)[0]
        self.assertIn("github.event_name == 'schedule'", condition)
        self.assertIn("github.ref == 'refs/heads/main'", condition)
        self.assertNotIn("github.event_name == 'push'", condition)
        self.assertNotIn("|| github.event_name == 'push'", condition)

    def test_manual_runs_and_pushes_cannot_dispatch_publisher(self):
        publisher_step = WORKFLOW.split("- name: Wake the verified publisher", 1)[1]
        condition = publisher_step.split("env:", 1)[0]
        self.assertNotIn("workflow_dispatch", condition)
        self.assertNotIn("push", condition)


if __name__ == "__main__":
    unittest.main()
