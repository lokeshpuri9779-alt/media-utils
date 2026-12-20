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
                    # The legacy publisher is intentionally manual-only and hard-disabled.
                    self.assertIn("on: workflow_dispatch", workflow)
                    self.assertIn("    if: false", workflow)
                    continue
                self.assertIn("github.event.workflow_run.head_branch == 'main'", workflow)
                self.assertIn("github.event.workflow_run.event != 'pull_request'", workflow)
                self.assertIn(
                    "github.event.workflow_run.head_repository.full_name == github.repository",
                    workflow,
                )

    def test_legacy_upload_workflows_are_hard_disabled(self):
        root = Path(__file__).resolve().parents[1] / ".github" / "workflows"
        for filename in (
            "astra-run11-upload.yml",
            "astra-paper-bridge-publish.yml",
            "astra-manual-caption-publish.yml",
            "astra-whistling-window-publish.yml",
        ):
            with self.subTest(workflow=filename):
                workflow = (root / filename).read_text(encoding="utf-8")
                self.assertIn("    if: false", workflow)
                self.assertIn("uses: actions/checkout@v4", workflow)
                self.assertIn("ASTRA_CHANNEL: rayvan", workflow)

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
