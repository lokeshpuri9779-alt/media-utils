from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
BATCH = (ROOT / ".github/workflows/astra-parallel-caption-batch.yml").read_text()
PUBLISH = (ROOT / ".github/workflows/astra-caption-lane-publish.yml").read_text()
RELEASE = (ROOT / ".github/workflows/astra-caption-release-bundle.yml").read_text()


class CaptionPublisherWorkflowContractTests(unittest.TestCase):
    def test_nine_lane_generation_is_scheduled_without_upload_permissions(self):
        self.assertIn('cron: "0 1 * * *"', BATCH)
        for lane in (
            "brain_puzzle", "science_explained", "india_gk",
            "money_business", "mystery", "geography_gk",
            "psychology", "what_if", "trending_topics",
        ):
            self.assertIn("lane: " + lane, BATCH)
        self.assertIn("max-parallel: 9", BATCH)
        self.assertIn("This workflow never uploads to YouTube.", BATCH)
        self.assertNotIn("YOUTUBE_REFRESH_TOKEN:", BATCH)

    def test_per_bundle_auto_trigger_is_disabled_until_serial_coordinator_exists(self):
        self.assertNotIn("workflow_run:", PUBLISH)
        self.assertIn("workflow_dispatch:", PUBLISH)
        self.assertIn("workflow_dispatch:", RELEASE)
        self.assertIn("Seal verified release bundle", RELEASE)

    def test_manual_single_item_mode_remains_protected_and_one_shot(self):
        self.assertIn("ASTRA_CAPTION_PUBLISH_MODE: ${{ inputs.mode }}", PUBLISH)
        self.assertIn("MODE: ${{ inputs.mode }}", PUBLISH)
        self.assertIn("publish_one_public_short", PUBLISH)
        self.assertIn("ASTRA_CAPTION_LANE_EXECUTE", PUBLISH)
        self.assertIn("if: env.ASTRA_CAPTION_PUBLISH_MODE == 'publish_one_public_short'", PUBLISH)
        self.assertIn("automatic_retry_authorized", (ROOT / "astra_v2/caption_lane_single_upload.py").read_text())


if __name__ == "__main__":
    unittest.main()
