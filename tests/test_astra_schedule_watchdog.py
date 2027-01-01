"""Unit tests for bounded ASTRA missed-caption-production recovery."""
import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "astra_schedule_watchdog.py"
spec = importlib.util.spec_from_file_location("astra_schedule_watchdog", SCRIPT)
module = importlib.util.module_from_spec(spec)
with patch.dict(os.environ, {"GITHUB_REPOSITORY": "example/repo"}):
    spec.loader.exec_module(module)


class WatchdogTests(TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 10, 22, 12, tzinfo=dt.timezone.utc)

    def run_watchdog(self, runs, *, event="schedule", ref="refs/heads/main",
                     auto="1", max_gap=25, failure_retry=15, cooldown=20,
                     upstream_branch="", upstream_workflow="", dispatch_result=True):
        env = {
            "GITHUB_EVENT_NAME": event,
            "GITHUB_REF": ref,
            "ASTRA_WATCHDOG_AUTO_RECOVERY": auto,
            "ASTRA_WATCHDOG_UPSTREAM_BRANCH": upstream_branch,
            "ASTRA_WATCHDOG_UPSTREAM_WORKFLOW": upstream_workflow,
            "GITHUB_STEP_SUMMARY": "",
        }
        with (
            patch.object(module, "NOW", self.now),
            patch.object(module, "MAX_GAP_MINUTES", max_gap),
            patch.object(module, "FAILURE_RETRY_MINUTES", failure_retry),
            patch.object(module, "RECOVERY_COOLDOWN_MINUTES", cooldown),
            patch.object(module, "get_json", return_value={"workflow_runs": runs}),
            patch.object(module, "dispatch_workflow", return_value=dispatch_result) as dispatch,
            patch.dict(os.environ, env, clear=False),
        ):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(module.main(), 0)
            parsed, _ = json.JSONDecoder().raw_decode(out.getvalue())
            return parsed, dispatch

    @staticmethod
    def run_record(created, *, event="schedule", status="completed",
                   conclusion="success", branch="main"):
        return {
            "event": event,
            "created_at": created,
            "head_branch": branch,
            "status": status,
            "conclusion": conclusion,
            "html_url": "https://github.com/example/repo/actions/runs/1",
        }

    def test_production_watchdog_checks_caption_generation_every_five_minutes(self):
        workflow = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "astra-schedule-watchdog.yml"
        content = workflow.read_text(encoding="utf-8")
        self.assertIn("cron: '4-59/5 * * * *'", content)
        self.assertIn("ASTRA_CAPTION_WORKFLOW: astra-parallel-caption-batch.yml", content)
        self.assertIn("ASTRA_WATCHDOG_MAX_GAP_MINUTES: '25'", content)
        self.assertIn("ASTRA_WATCHDOG_PLANNED_SLOTS_UTC: '01:30,07:30,10:30'", content)
        self.assertIn("ASTRA_WATCHDOG_SLOT_GRACE_MINUTES: '90'", content)
        self.assertIn("ASTRA_WATCHDOG_RECOVERY_COOLDOWN_MINUTES: '20'", content)
        self.assertIn("ASTRA_WATCHDOG_AUTO_RECOVERY: '1'", content)
        self.assertIn("ASTRA Caption Batch Stale-Run Reaper", content)

    def test_recent_schedule_is_ok(self):
        result, dispatch = self.run_watchdog([
            self.run_record("2026-10-22T11:55:00Z")
        ])
        self.assertFalse(result["alert"])
        self.assertFalse(result["recovery_dispatched"])
        dispatch.assert_not_called()

    def test_stale_schedule_dispatches_one_main_branch_recovery(self):
        result, dispatch = self.run_watchdog([
            self.run_record("2026-10-22T05:00:00Z")
        ])
        self.assertTrue(result["alert"])
        self.assertEqual(result["recovery_reason"], "caption_activity_gap")
        self.assertTrue(result["recovery_dispatched"])
        dispatch.assert_called_once_with()

    def test_activity_after_planned_slot_is_not_a_gap(self):
        # Nine-lane cut: slots 01:30/07:30/10:30 UTC. Activity at 11:34
        # covers the 10:30 slot even though >25 min elapsed since it.
        result, dispatch = self.run_watchdog([
            self.run_record("2026-10-22T11:34:00Z")
        ])
        self.assertEqual(result["planned_slots_utc"], ["01:30", "07:30", "10:30"])
        self.assertFalse(result["alert"])
        self.assertFalse(result["recovery_dispatched"])
        dispatch.assert_not_called()

    def test_missed_planned_slot_dispatches_after_grace(self):
        # Last activity covers 07:30 slot; 10:30 slot missed, grace ends 12:00.
        result, dispatch = self.run_watchdog([
            self.run_record("2026-10-22T07:31:00Z")
        ])
        self.assertEqual(result["recovery_reason"], "caption_activity_gap")
        self.assertTrue(result["recovery_dispatched"])
        dispatch.assert_called_once_with()

    def test_failed_recovery_cooldown_is_bounded_to_twenty_minutes(self):
        result, dispatch = self.run_watchdog([
            self.run_record(
                "2026-10-22T11:44:00Z",
                event="workflow_dispatch",
                conclusion="failure",
            )
        ])
        self.assertEqual(result["recovery_reason"], "recent_caption_failure")
        self.assertEqual(result["recovery_cooldown_minutes"], 20)
        self.assertEqual(result["recovery_skipped_reason"], "recovery_cooldown_active")
        dispatch.assert_not_called()

    def test_active_caption_run_blocks_duplicate_recovery(self):
        result, dispatch = self.run_watchdog([
            self.run_record("2026-10-22T05:00:00Z", status="in_progress", conclusion=None)
        ])
        self.assertTrue(result["alert"])
        self.assertEqual(result["active_caption_runs"], 1)
        self.assertEqual(result["recovery_skipped_reason"], "caption_run_already_active")
        dispatch.assert_not_called()

    def test_recent_manual_dispatch_counts_as_caption_activity(self):
        result, dispatch = self.run_watchdog([
            self.run_record("2026-10-22T11:50:00Z", event="workflow_dispatch")
        ])
        self.assertFalse(result["alert"])
        dispatch.assert_not_called()

    def test_failed_run_retries_after_bounded_failure_delay(self):
        result, dispatch = self.run_watchdog([
            self.run_record("2026-10-22T10:00:00Z", conclusion="failure")
        ])
        self.assertEqual(result["recovery_reason"], "recent_caption_failure")
        self.assertTrue(result["recovery_dispatched"])
        dispatch.assert_called_once_with()

    def test_recent_failure_waits_for_retry_delay(self):
        result, dispatch = self.run_watchdog([
            self.run_record("2026-10-22T11:46:00Z", conclusion="failure")
        ])
        self.assertFalse(result["alert"])
        dispatch.assert_not_called()

    def test_recent_recovery_cooldown_blocks_duplicate_dispatch(self):
        result, dispatch = self.run_watchdog(
            [self.run_record("2026-10-22T10:00:00Z", event="workflow_dispatch")],
            max_gap=60, cooldown=120,
        )
        self.assertTrue(result["alert"])
        self.assertEqual(result["recovery_skipped_reason"], "recovery_cooldown_active")
        dispatch.assert_not_called()

    def test_pull_request_never_dispatches_production_caption_run(self):
        result, dispatch = self.run_watchdog(
            [self.run_record("2026-10-22T05:00:00Z")],
            event="pull_request", ref="refs/pull/1153/merge",
        )
        self.assertEqual(result["recovery_skipped_reason"], "untrusted_trigger_or_ref")
        self.assertFalse(result["recovery_dispatched"])
        dispatch.assert_not_called()

    def test_trusted_ten_minute_scheduled_check_can_trigger_recovery(self):
        result, dispatch = self.run_watchdog(
            [self.run_record("2026-10-22T05:00:00Z")],
            event="workflow_run",
            upstream_branch="main",
            upstream_workflow="ASTRA Ten-Minute Development Checks",
        )
        self.assertTrue(result["recovery_dispatched"])
        dispatch.assert_called_once_with()

    def test_trusted_caption_stale_reaper_scheduled_check_can_trigger_recovery(self):
        result, dispatch = self.run_watchdog(
            [self.run_record("2026-10-22T05:00:00Z")],
            event="workflow_run",
            upstream_branch="main",
            upstream_workflow="ASTRA Caption Batch Stale-Run Reaper",
        )
        self.assertTrue(result["recovery_dispatched"])
        dispatch.assert_called_once_with()

    def test_untrusted_workflow_run_cannot_dispatch(self):
        result, dispatch = self.run_watchdog(
            [self.run_record("2026-10-22T05:00:00Z")],
            event="workflow_run",
            upstream_branch="feature",
            upstream_workflow="ASTRA Ten-Minute Development Checks",
        )
        self.assertEqual(result["recovery_skipped_reason"], "untrusted_trigger_or_ref")
        self.assertFalse(result["recovery_dispatched"])
        dispatch.assert_not_called()

    def test_auto_recovery_defaults_to_disabled(self):
        with (
            patch.object(module, "NOW", self.now),
            patch.object(module, "get_json", return_value={"workflow_runs": [
                self.run_record("2026-10-22T05:00:00Z")
            ]}),
            patch.object(module, "dispatch_workflow") as dispatch,
            patch.dict(os.environ, {
                "GITHUB_EVENT_NAME": "schedule",
                "GITHUB_REF": "refs/heads/main",
            }, clear=True),
        ):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(module.main(), 0)
            result, _ = json.JSONDecoder().raw_decode(out.getvalue())
        self.assertEqual(result["recovery_skipped_reason"], "auto_recovery_disabled")
        self.assertFalse(result["recovery_dispatched"])
        dispatch.assert_not_called()

    def test_disabled_auto_recovery_stays_monitor_only(self):
        result, dispatch = self.run_watchdog(
            [self.run_record("2026-10-22T05:00:00Z")], auto="0",
        )
        self.assertEqual(result["recovery_skipped_reason"], "auto_recovery_disabled")
        self.assertFalse(result["recovery_dispatched"])
        dispatch.assert_not_called()

    def test_empty_main_history_dispatches_recovery(self):
        result, dispatch = self.run_watchdog([])
        self.assertEqual(result["recovery_reason"], "caption_activity_gap")
        self.assertTrue(result["recovery_dispatched"])
        dispatch.assert_called_once_with()

    def test_github_api_failure_is_not_reported_as_a_successful_check(self):
        with patch.object(module, "NOW", self.now), patch.object(
            module, "get_json", side_effect=OSError("GitHub API unavailable")
        ), patch.dict(os.environ, {
            "GITHUB_EVENT_NAME": "schedule",
            "GITHUB_REF": "refs/heads/main",
            "ASTRA_WATCHDOG_AUTO_RECOVERY": "1",
        }, clear=False):
            with self.assertRaisesRegex(OSError, "GitHub API unavailable"):
                module.main()

    def test_dispatch_helper_targets_main_caption_workflow(self):
        captured = {}

        class Response:
            status = 204
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["method"] = request.get_method()
            captured["body"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return Response()

        with patch.dict(os.environ, {"GH_TOKEN": "test-token"}, clear=False):
            with patch.object(module.urllib.request, "urlopen", side_effect=fake_urlopen):
                self.assertTrue(module.dispatch_workflow())

        self.assertTrue(captured["url"].endswith("/actions/workflows/astra-parallel-caption-batch.yml/dispatches"))
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["body"], {"ref": "main"})
        self.assertEqual(captured["timeout"], 25)

    def test_non_main_branch_runs_do_not_count_as_production_activity(self):
        result, dispatch = self.run_watchdog([
            self.run_record("2026-10-22T11:59:00Z", event="workflow_dispatch", branch="feature")
        ])
        self.assertTrue(result["recovery_dispatched"])
        dispatch.assert_called_once_with()

    def test_active_push_triggered_caption_run_blocks_duplicate_recovery(self):
        result, dispatch = self.run_watchdog([
            self.run_record(
                "2026-10-22T11:40:00Z", event="push",
                status="in_progress", conclusion=None,
            )
        ], max_gap=10)
        self.assertTrue(result["alert"])
        self.assertEqual(result["active_caption_runs"], 1)
        self.assertEqual(result["recovery_skipped_reason"], "caption_run_already_active")
        dispatch.assert_not_called()


if __name__ == "__main__":
    import unittest
    unittest.main()
