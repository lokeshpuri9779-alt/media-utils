from pathlib import Path
import unittest


class StudioFullPreviewWorkflowScopeTests(unittest.TestCase):
    def test_source_collector_changes_use_source_health_checks_not_visual_pack_preview(self):
        workflow = Path(".github/workflows/studio-full-preview-qa.yml").read_text(encoding="utf-8")
        trigger = workflow.split("  push:", 1)[1].split("  workflow_dispatch:", 1)[0]
        pull_request = workflow.split("  pull_request:", 1)[1].split("concurrency:", 1)[0]
        for section in (trigger, pull_request):
            self.assertNotIn("astra_v2/trend_source_collector.py", section)
            self.assertNotIn("tools/astra_live_source_health.py", section)
            self.assertNotIn("tests/test_astra_live_source_health.py", section)
            self.assertNotIn(".github/workflows/studio-full-preview-qa.yml", section)


if __name__ == "__main__":
    unittest.main()
