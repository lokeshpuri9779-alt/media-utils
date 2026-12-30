from pathlib import Path
import unittest

from astra_v2.caption_batch_aggregator import REQUIRED_BATCH_LANES
from astra_v2.github_local_story_generator import LANES, ENGAGEMENT_FORMATS


ROOT = Path(__file__).resolve().parents[1]
BATCH = (ROOT / ".github/workflows/astra-parallel-caption-batch.yml").read_text()
SINGLE_LANE = (ROOT / ".github/workflows/astra-local-story-to-caption.yml").read_text()
PUBLISH = (ROOT / ".github/workflows/astra-caption-lane-publish.yml").read_text()
RELEASE = (ROOT / ".github/workflows/astra-caption-release-bundle.yml").read_text()
COORDINATOR = (ROOT / ".github/workflows/astra-caption-release-publish-coordinator.yml").read_text()
REVIEW_GENERATE = (ROOT / ".github/workflows/astra-caption-short-review-generation.yml").read_text()
REVIEW_RENDER = (ROOT / ".github/workflows/astra-approved-caption-short-review-render.yml").read_text()


class CaptionPublisherWorkflowContractTests(unittest.TestCase):

    def test_review_generation_artifact_name_matches_render_consumer(self):
        self.assertIn("name: rayvan-caption-short-review-\u0024{{ github.run_id }}", REVIEW_GENERATE)
        self.assertIn("name: rayvan-caption-short-review-\u0024{{ inputs.generation_run_id }}", REVIEW_RENDER)
        self.assertNotIn("rayvan-caption-short-generate-render-review-", REVIEW_RENDER)

    def test_nine_lane_generation_is_scheduled_without_upload_permissions(self):
        self.assertIn('cron: "0,15,30,45 0-2,4-6,8-10,12-14,16-18,20-22 * * *"', BATCH)
        self.assertIn('cron: "0,20,40 3,7,11,15,19,23 * * *"', BATCH)
        self.assertIn("Select all nine topic lanes", BATCH)
        self.assertIn("max-parallel: 9", BATCH)
        self.assertIn("select-all-lanes", BATCH)
        for lane in (
            "brain_puzzle", "science_explained", "india_gk",
            "money_business", "mystery", "geography_gk",
            "psychology", "what_if", "trending_topics",
        ):
            self.assertIn(lane, BATCH)
        self.assertIn("max-parallel: 9", BATCH)
        self.assertIn("No YouTube upload.", BATCH)
        self.assertNotIn("YOUTUBE_REFRESH_TOKEN:", BATCH)

    def test_all_astra_shared_state_writers_share_one_queued_concurrency_group(self):
        writer_workflows = (
            ".github/workflows/astra-parallel-caption-batch.yml",
            ".github/workflows/astra-local-story-to-caption.yml",
            ".github/workflows/astra-v2-publish.yml",
            ".github/workflows/astra-v2-pending-status-poller.yml",
            ".github/workflows/astra-caption-lane-publish.yml",
            ".github/workflows/astra-caption-lane-recover.yml",
            ".github/workflows/astra-v2-reconcile-failed-preload.yml",
            ".github/workflows/astra-story-factory.yml",
            ".github/workflows/astra-story-proposals.yml",
            ".github/workflows/astra-gemini-proposal-batch.yml",
            ".github/workflows/astra-recover-gemini-inventory.yml",
            ".github/workflows/astra-editorial-candidate-report.yml",
        )
        for path in writer_workflows:
            with self.subTest(workflow=path):
                source = (ROOT / path).read_text(encoding="utf-8")
                self.assertIn("group: astra-shared-state-writer", source)
                self.assertIn("queue: max", source)
                self.assertIn("cancel-in-progress: false", source)

    def test_nine_lane_coordinator_shares_state_lock(self):
        coordinator = (ROOT / ".github/workflows/astra-caption-nine-lane-coordinator.yml").read_text()
        self.assertIn("group: astra-shared-state-writer", coordinator)
        self.assertIn("queue: max", coordinator)

    def test_batch_lane_registry_matches_generator_and_aggregator(self):
        expected = {
            "brain_puzzle", "science_explained", "india_gk",
            "money_business", "mystery", "geography_gk",
            "psychology", "what_if", "trending_topics",
        }
        self.assertEqual(set(REQUIRED_BATCH_LANES), expected)
        self.assertTrue(expected.issubset(set(LANES)))

    def test_release_publish_dispatch_requires_explicit_intent_and_successful_seal(self):
        coordinator = (ROOT / ".github/workflows/astra-caption-release-publish-coordinator.yml").read_text()
        self.assertIn("workflow_run:", coordinator)
        self.assertIn("ASTRA Caption Release Bundle - Verify and Seal", coordinator)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", coordinator)
        self.assertIn("publish_after_release", RELEASE)
        self.assertIn("default: false", RELEASE)
        self.assertIn("astra-caption-publish-intent-", RELEASE)
        self.assertIn('if [ "$publish" != "true" ]', coordinator)
        self.assertIn("gh workflow run astra-caption-lane-publish.yml", coordinator)
        self.assertIn("mode=publish_one_public_short", coordinator)
        self.assertIn("actions: write", coordinator)
        self.assertNotIn("YOUTUBE_REFRESH_TOKEN", coordinator)

    def test_publisher_stays_manual_and_release_dispatch_is_separate(self):
        self.assertNotIn("workflow_run:", PUBLISH)
        self.assertIn("workflow_dispatch:", PUBLISH)
        self.assertIn("workflow_dispatch:", RELEASE)
        self.assertIn("Seal verified release bundle", RELEASE)
        self.assertIn("workflow_run:", COORDINATOR)

    def test_live_upload_consumes_durable_attempt_before_youtube_call(self):
        reserve = PUBLISH.index("Reserve durable one-time attempt before upload")
        upload = PUBLISH.index("Upload one caption-only Short")
        reconcile = PUBLISH.index("Reconcile confirmed publication to durable ASTRA history")
        self.assertLess(reserve, upload)
        self.assertLess(upload, reconcile)
        self.assertIn("python -m astra_v2.caption_lane_attempt_ledger", PUBLISH)
        self.assertIn("--attempt-ledger", PUBLISH)
        self.assertIn("push origin HEAD:refs/heads/astra-state", PUBLISH)
        self.assertIn("steps.reserve-attempt.outputs.state_sha", PUBLISH)
        self.assertIn("attempt_ledger_path", (ROOT / "astra_v2/caption_lane_single_upload.py").read_text())

    def test_manual_single_item_mode_remains_protected_and_one_shot(self):
        self.assertIn("ASTRA_CAPTION_PUBLISH_MODE: ${{ inputs.mode }}", PUBLISH)
        self.assertIn("MODE: ${{ inputs.mode }}", PUBLISH)
        self.assertIn("publish_one_public_short", PUBLISH)
        self.assertIn("ASTRA_CAPTION_LANE_EXECUTE", PUBLISH)
        self.assertNotIn("branch_protected", PUBLISH)
        self.assertNotIn("branches/main\" --jq '.protected'", PUBLISH)
        self.assertIn("Branch protection is not a publication prerequisite", PUBLISH)
        self.assertIn("refs/heads/main", PUBLISH)
        self.assertIn("ASTRA_CAPTION_LANE_EXECUTE", PUBLISH)
        self.assertIn("if: env.ASTRA_CAPTION_PUBLISH_MODE == 'publish_one_public_short'", PUBLISH)
        self.assertIn("automatic_retry_authorized", (ROOT / "astra_v2/caption_lane_single_upload.py").read_text())


    def test_generation_job_is_read_only_and_aggregator_write_is_scoped(self):
        self.assertIn("permissions:\n  contents: read", BATCH)
        aggregate = BATCH.split("  aggregate-history:", 1)[1]
        self.assertIn("permissions:\n      contents: write", aggregate)
        generation = BATCH.split("  generate-and-render:", 1)[1].split("  aggregate-history:", 1)[0]
        self.assertNotIn("contents: write", generation)
        self.assertNotIn("YOUTUBE_CLIENT_ID", generation)
        self.assertNotIn("YOUTUBE_CLIENT_SECRET", generation)
        self.assertNotIn("YOUTUBE_REFRESH_TOKEN", generation)
        self.assertIn("Upload this lane's review package", generation)

    def test_generation_jobs_have_bounded_runtime_and_cancellation_policy(self):
        self.assertIn("cancel-in-progress: false", BATCH)
        self.assertIn("max-parallel: 9", BATCH)
        self.assertIn("timeout-minutes: 55", BATCH)
        self.assertIn("35m", BATCH)
        self.assertIn("8m", BATCH)
        self.assertIn("timeout-minutes: 35", BATCH)
        self.assertIn("timeout-minutes: 10", BATCH)

    def test_aggregator_has_a_bounded_runtime(self):
        aggregate = BATCH.split("  aggregate-history:", 1)[1]
        self.assertIn("timeout-minutes: 10", aggregate)

    def test_nine_lane_outputs_are_separate_review_artifacts(self):
        for lane in (
            "brain_puzzle", "science_explained", "india_gk",
            "money_business", "mystery", "geography_gk",
            "psychology", "what_if", "trending_topics",
        ):
            self.assertIn(lane, BATCH)
            self.assertIn("output/${{ matrix.lane }}/", BATCH)
        self.assertIn("name: astra-short-${{ matrix.lane }}-${{ github.run_id }}", BATCH)
        self.assertIn("retention-days: 7", BATCH)


    def test_all_nine_production_lanes_have_explicit_engagement_formats(self):
        required = {
            "brain_puzzle", "science_explained", "india_gk",
            "money_business", "mystery", "geography_gk",
            "psychology", "what_if", "trending_topics",
        }
        self.assertTrue(required.issubset(ENGAGEMENT_FORMATS))
        for lane in required:
            self.assertTrue(ENGAGEMENT_FORMATS[lane], lane)


if __name__ == "__main__":
    unittest.main()
