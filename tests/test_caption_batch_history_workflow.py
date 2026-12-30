import unittest
from pathlib import Path


class CaptionBatchHistoryWorkflowTests(unittest.TestCase):
    def test_latest_main_snapshot_is_loaded_before_aggregation(self):
        workflow = Path(
            ".github/workflows/astra-parallel-caption-batch.yml"
        ).read_text(encoding="utf-8")
        refresh = workflow.index("git reset --hard origin/main")
        aggregate = workflow.index(
            "python -m astra_v2.caption_batch_aggregator"
        )
        self.assertLess(refresh, aggregate)

    def test_stale_history_proposals_are_merged_against_latest_remote_on_retry(self):
        workflow = Path(
            ".github/workflows/astra-parallel-caption-batch.yml"
        ).read_text(encoding="utf-8")
        push_step = workflow.split(
            "- name: Persist shared originality history with deterministic merge and retry",
            1,
        )[1].split("- name: Record history persistence outcome", 1)[0]
        self.assertIn("for attempt in 1 2 3", push_step)
        self.assertIn("git fetch origin main", push_step)
        self.assertIn("git reset --hard origin/main", push_step)
        self.assertIn("merge_story_history_files", push_step)
        self.assertIn("git push origin HEAD:main", push_step)
        self.assertNotIn("git rebase origin/main", push_step)
        self.assertIn('write_status "failed_retry_exhausted"', push_step)


    def test_same_lane_retries_are_serialized_without_global_batch_lock(self):
        workflow = Path(
            ".github/workflows/astra-parallel-caption-batch.yml"
        ).read_text(encoding="utf-8")
        matrix_job = workflow.split("generate-and-render:", 1)[1].split(
            "aggregate-history:", 1
        )[0]
        self.assertIn("group: astra-caption-production-${{ matrix.lane }}", matrix_job)
        self.assertIn("cancel-in-progress: false", matrix_job)
        self.assertIn("queue: max", matrix_job)
        self.assertNotIn("\nconcurrency:\n  group: astra-caption-production\n", workflow)

    def test_lane_and_history_queues_preserve_pending_work(self):
        workflow = Path(
            ".github/workflows/astra-parallel-caption-batch.yml"
        ).read_text(encoding="utf-8")
        matrix_job = workflow.split("generate-and-render:", 1)[1].split(
            "aggregate-history:", 1
        )[0]
        history_job = workflow.split("aggregate-history:", 1)[1]
        self.assertIn("queue: max", matrix_job)
        self.assertIn("queue: max", history_job)
        self.assertIn("group: astra-shared-state-writer", history_job)
        self.assertIn("cancel-in-progress: false", history_job)

    def test_nine_lane_matrix_keeps_runner_parallelism_bounded(self):
        workflow = Path(
            ".github/workflows/astra-parallel-caption-batch.yml"
        ).read_text(encoding="utf-8")
        matrix = workflow.split("generate-and-render:", 1)[1].split(
            "steps:", 1
        )[0]
        selector = workflow.split("select-all-lanes:", 1)[1].split(
            "generate-and-render:", 1
        )[0]
        self.assertIn("max-parallel: 9", matrix)
        self.assertIn("matrix: ${{ fromJSON(needs.select-all-lanes.outputs.matrix) }}", matrix)
        for lane in (
            "brain_puzzle", "science_explained", "india_gk",
            "money_business", "mystery", "geography_gk",
            "psychology", "what_if", "trending_topics",
        ):
            with self.subTest(lane=lane):
                self.assertIn(f'"lane":"{lane}"', selector)


    def test_aggregation_uses_bundled_imageio_ffmpeg_instead_of_slow_apt_install(self):
        workflow = Path(
            ".github/workflows/astra-parallel-caption-batch.yml"
        ).read_text(encoding="utf-8")
        bootstrap = workflow.split(
            "- name: Ensure FFmpeg is available for rendered-package verification",
            1,
        )[1].split("- name: Verify rendered packages", 1)[0]
        self.assertIn("imageio-ffmpeg==0.6.0", bootstrap)
        self.assertIn("imageio_ffmpeg.get_ffmpeg_exe()", bootstrap)
        self.assertIn('echo "$RUNNER_TEMP/astra-ffmpeg-bin" >> "$GITHUB_PATH"', bootstrap)
        self.assertNotIn("apt-get", bootstrap)

    def test_batch_report_separates_render_success_from_history_persistence(self):
        workflow = Path(
            ".github/workflows/astra-parallel-caption-batch.yml"
        ).read_text(encoding="utf-8")
        outcome = workflow.split(
            "- name: Record history persistence outcome in batch report",
            1,
        )[1].split("- name: Publish final history persistence status", 1)[0]
        self.assertIn("if: always()", outcome)
        self.assertIn('report["history_persistence_status"] = status', outcome)
        self.assertIn('report["history_persistence_succeeded"]', outcome)
        self.assertIn('report["review_only"] = True', outcome)
        self.assertIn('report["published"] = False', outcome)

    def test_batch_report_upload_survives_history_push_failure(self):
        workflow = Path(
            ".github/workflows/astra-parallel-caption-batch.yml"
        ).read_text(encoding="utf-8")
        report_step = workflow.split(
            "- name: Upload batch report", 1
        )[1].split("with:", 1)[0]
        self.assertIn("if: always()", report_step)


if __name__ == "__main__":
    unittest.main()
