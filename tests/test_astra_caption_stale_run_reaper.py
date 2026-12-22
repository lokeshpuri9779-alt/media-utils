import unittest
from datetime import datetime, timezone

from scripts.astra_caption_stale_run_reaper import stale_run_ids


class StaleCaptionRunReaperTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)

    def test_selects_only_in_progress_runs_older_than_cutoff(self):
        runs = [
            {"id": 1, "status": "in_progress", "created_at": "2026-12-22T08:00:00Z", "run_started_at": "2026-12-22T08:00:00Z"},
            {"id": 2, "status": "in_progress", "created_at": "2026-12-22T07:00:00Z", "run_started_at": "2026-12-22T10:00:00Z"},
            {"id": 3, "status": "completed", "created_at": "2026-12-22T07:00:00Z", "run_started_at": "2026-12-22T07:00:00Z"},
            {"id": 4, "status": "queued", "created_at": "2026-12-22T07:00:00Z"},
        ]
        self.assertEqual(stale_run_ids(runs, self.now, 150), [1])

    def test_keeps_run_exactly_at_cutoff(self):
        runs = [{"id": 7, "status": "in_progress", "run_started_at": "2026-12-22T09:30:00Z"}]
        self.assertEqual(stale_run_ids(runs, self.now, 150), [])

    def test_ignores_malformed_or_missing_start_records(self):
        runs = [
            {"status": "in_progress", "run_started_at": "2026-12-22T07:00:00Z"},
            {"id": 8, "status": "in_progress"},
            {"id": "9", "status": "in_progress", "run_started_at": "2026-12-22T07:00:00Z"},
        ]
        self.assertEqual(stale_run_ids(runs, self.now, 150), [])

    def test_supports_offset_aware_timestamps(self):
        runs = [{"id": 10, "status": "in_progress", "run_started_at": "2026-12-22T09:00:00+00:00"}]
        self.assertEqual(stale_run_ids(runs, self.now, 150), [10])

    def test_does_not_cancel_a_recently_started_run_that_waited_in_queue(self):
        runs = [{
            "id": 11,
            "status": "in_progress",
            "created_at": "2026-12-21T00:00:00Z",
            "run_started_at": "2026-12-22T11:55:00Z",
        }]
        self.assertEqual(stale_run_ids(runs, self.now, 150), [])


if __name__ == "__main__":
    unittest.main()
