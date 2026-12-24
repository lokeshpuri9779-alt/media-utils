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


if __name__ == "__main__":
    unittest.main()


class StudioFullPreviewWorkflowTests(unittest.TestCase):
    def test_studio_preview_builds_local_pending_pack_without_expired_artifact(self):
        workflow = Path(".github/workflows/studio-full-preview-qa.yml").read_text(encoding="utf-8")
        self.assertNotIn("run-id: 45008240518", workflow)
        self.assertNotIn("astra-original-visual-pack", workflow)
        self.assertNotIn("actions/download-artifact@v4", workflow)
        self.assertIn("cairosvg==2.7.1", workflow)
        self.assertIn("Generate minimal pending-review production pack for Studio gate", workflow)
        self.assertIn("validate_library(root)", workflow)
        self.assertIn('"status": "pending_review"', workflow)
        self.assertIn("ASTRA_PENDING_PRODUCTION_PACK_VERIFIED", workflow)

    def test_pending_production_art_is_still_rejected_and_qa_fixtures_are_isolated(self):
        workflow = Path(".github/workflows/studio-full-preview-qa.yml").read_text(encoding="utf-8")
        self.assertIn("ASTRA_PENDING_PRODUCTION_ASSETS_REJECTED", workflow)
        self.assertIn("qa-approved-fixtures", workflow)
        self.assertIn("ASTRA_ISOLATED_QA_FIXTURE_COMPOSITED", workflow)
        self.assertIn("Require confirmed asset-pack use in narrated render", workflow)
