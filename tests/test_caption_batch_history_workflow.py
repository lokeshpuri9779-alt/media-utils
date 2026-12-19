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

    def test_stale_history_proposals_are_not_rebased_and_retried(self):
        workflow = Path(
            ".github/workflows/astra-parallel-caption-batch.yml"
        ).read_text(encoding="utf-8")
        push_step = workflow.split(
            "- name: Commit shared originality history without rebasing stale proposals",
            1,
        )[1]
        self.assertIn("git push origin HEAD:main", push_step)
        self.assertNotIn("git rebase origin/main", push_step)
        self.assertNotIn("for attempt in 1 2 3", push_step)


if __name__ == "__main__":
    unittest.main()
