"""Safety tests for failed-preload pending-upload reconciliation."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2 import reconcile_only


class ReconcileOnlyTests(unittest.TestCase):
    def test_empty_pending_queue_makes_no_youtube_connection(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path.cwd()
            try:
                os.chdir(tmp)
                Path("astra_v2_state.json").write_text(
                    '{"version":2,"pending":{},"published":{}}', encoding="utf-8")
                with patch.object(reconcile_only, "Youtube") as youtube:
                    report = reconcile_only.main()
                youtube.assert_not_called()
                self.assertEqual(report["outcome"], "no_pending")
                self.assertEqual(report["mode"], "reconcile_only")
            finally:
                os.chdir(old)

    def test_confirmed_public_video_is_added_to_verified_story_history(self):
        import json
        from astra_v2 import preflight

        class FakeYoutube:
            def status(self, video_id):
                self.asserted_video_id = video_id
                return {"privacyStatus": "public", "uploadStatus": "processed"}

        with tempfile.TemporaryDirectory() as tmp:
            history_path = Path(tmp) / "astra_story_history.json"
            state = {
                "version": 2,
                "day": "2026-12-21",
                "confirmed_today": 0,
                "pending": {
                    "video-confirmed-1": {
                        "content_id": "story-confirmed-1",
                        "title": "A verified story",
                        "plot_fingerprint": "fingerprint-123",
                        "story_beats": [{"speech": "The ending is confirmed."}],
                        "day": "2026-12-21",
                    }
                },
                "published": {},
            }
            with patch.dict(os.environ, {"ASTRA_STORY_HISTORY_PATH": str(history_path)}), \
                 patch.object(preflight, "record_verified_video"):
                confirmed, pending, review = preflight.reconcile_pending(
                    FakeYoutube(), state, "rayvan")
            self.assertEqual(confirmed, ["video-confirmed-1"])
            self.assertEqual(pending, [])
            self.assertEqual(review, [])
            records = json.loads(history_path.read_text(encoding="utf-8"))["stories"]
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["content_id"], "story-confirmed-1")
            self.assertEqual(records[0]["video_id"], "video-confirmed-1")
            self.assertEqual(records[0]["plot_fingerprint"], "fingerprint-123")
            self.assertNotIn("pending_preload_wake", state)

    def test_failure_reconciler_is_restricted_to_trusted_main_runs(self):
        workflow = (Path(__file__).resolve().parents[1] /
                    ".github/workflows/astra-v2-reconcile-failed-preload.yml").read_text(
                        encoding="utf-8")
        self.assertIn("github.event.workflow_run.head_branch == 'main'", workflow)
        self.assertIn("github.event.workflow_run.event != 'pull_request'", workflow)
        self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository", workflow)

    def test_all_workflow_run_production_jobs_require_trusted_main_source(self):
        root = Path(__file__).resolve().parents[1] / ".github" / "workflows"
        for filename in (
            "astra-v2-reconcile-failed-preload.yml",
            "astra-v2-longform.yml",
            "astra-v2-publish.yml",
        ):
            with self.subTest(workflow=filename):
                workflow = (root / filename).read_text(encoding="utf-8")
                if filename == "astra-v2-publish.yml":
                    # The verified publisher is event-driven by the queue wake
                    # dispatch; it remains available for deliberate recovery.
                    self.assertIn("workflow_dispatch:", workflow)
                    self.assertIn("repository_dispatch:", workflow)
                    self.assertIn("types: [astra-publish-due]", workflow)
                    self.assertNotIn("if: false", workflow)
                    self.assertNotIn("workflow_run:", workflow)
                else:
                    self.assertIn("github.event.workflow_run.head_branch == 'main'", workflow)
                    self.assertIn("github.event.workflow_run.event != 'pull_request'", workflow)
                    self.assertIn(
                        "github.event.workflow_run.head_repository.full_name == github.repository",
                        workflow,
                    )

    def test_pending_poller_restores_and_persists_verified_story_history(self):
        workflow = (Path(__file__).resolve().parents[1] /
                    ".github/workflows/astra-v2-pending-status-poller.yml").read_text(
                        encoding="utf-8")
        self.assertIn("git checkout origin/astra-state -- astra_story_history.json", workflow)
        self.assertIn("ASTRA_STORY_HISTORY_PATH: astra_story_history.json", workflow)
        self.assertIn(
            "for f in astra_v2_state.json performance.json SHORTS.md astra_story_history.json; do",
            workflow,
        )

    def test_invalid_journal_fails_closed_before_youtube(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path.cwd()
            try:
                os.chdir(tmp)
                Path("astra_v2_state.json").write_text("{}", encoding="utf-8")
                with patch.object(reconcile_only, "Youtube") as youtube:
                    with self.assertRaisesRegex(RuntimeError, "invalid V2 journal"):
                        reconcile_only.main()
                youtube.assert_not_called()
            finally:
                os.chdir(old)


if __name__ == "__main__":
    unittest.main()
