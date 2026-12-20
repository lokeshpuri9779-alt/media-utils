from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
QUEUE_CHECK = (ROOT / ".github/workflows/astra-v2-publish-queue-check.yml").read_text()


class AstraQueueDiagnosticWorkflowTests(unittest.TestCase):
    def test_queue_diagnostic_is_manual_only(self):
        self.assertIn("workflow_dispatch:", QUEUE_CHECK)
        self.assertNotIn("schedule:", QUEUE_CHECK)
        self.assertNotIn("push:", QUEUE_CHECK)
        self.assertNotIn("repository_dispatch:", QUEUE_CHECK)

    def test_queue_diagnostic_is_read_only_and_never_wakes_publisher(self):
        self.assertIn("permissions:\n  contents: read\n  actions: read", QUEUE_CHECK)
        self.assertNotIn("gh api --method POST", QUEUE_CHECK)
        self.assertNotIn("astra-publish-due", QUEUE_CHECK)
        self.assertNotIn("Wake the verified publisher", QUEUE_CHECK)


if __name__ == "__main__":
    unittest.main()
