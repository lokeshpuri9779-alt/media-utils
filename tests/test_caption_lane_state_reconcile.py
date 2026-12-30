"""Tests for idempotent caption upload state reconciliation."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from astra_v2.caption_lane_state_reconcile import reconcile_confirmed_caption_upload

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)


class CaptionLaneStateReconcileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.state_path = self.root / "astra_v2_state.json"
        self.duplicate_path = self.root / "astra_duplicate_protection.json"
        self.result_path = self.root / "upload-result.json"
        self.attempt_path = self.root / "upload-attempt.json"
        self.attempt_path.write_text(json.dumps({
            "schema": "astra.caption.lane_upload_attempt.v1",
            "status": "attempt_consumed_before_upload_call",
            "automatic_retry": False,
            "attempt_id": "attempt-1",
            "candidate_id": "candidate-1",
            "channel_id": "UC" + "a"*22,
            "video_sha256": "a" * 64,
        }))
        self.state_path.write_text(json.dumps({
            "version": 2, "day": "2026-12-12", "attempts": 1,
            "confirmed_today": 1, "published": {}, "pending": {},
        }))
        self.duplicate_path.write_text(json.dumps({
            "schema_version": 1, "published": {}, "stories": [],
        }))
        self.result_path.write_text(json.dumps({
            "schema": "astra.caption.lane_upload_result.v1",
            "status": "public_upload_confirmed", "published": True,
            "privacy_status": "public", "upload_status": "processed", "automatic_retry": False, "attempt_id": "attempt-1",
            "candidate_id": "candidate-1", "video_id": "abcdefghijk",
            "channel_id": "UC" + "a"*22,
            "url": "https://www.youtube.com/watch?v=abcdefghijk",
            "title": "A Science Short",
            "recorded_at": "2026-12-13T12:00:00+00:00",
            "uploaded_at": "2026-12-13T12:00:00+00:00",
        }))

    def tearDown(self):
        self.tmp.cleanup()

    def test_atomic_write_persists_file_and_leaves_no_temporary_file(self):
        from astra_v2.caption_lane_state_reconcile import _atomic_write

        target = self.root / "atomic.json"
        _atomic_write(target, {"value": "durable"})
        self.assertEqual(json.loads(target.read_text()), {"value": "durable"})
        self.assertFalse((self.root / "atomic.json.caption-lane.tmp").exists())

    def test_atomic_write_rejects_preexisting_temporary_file(self):
        from astra_v2.caption_lane_state_reconcile import _atomic_write

        target = self.root / "atomic.json"
        temporary = self.root / "atomic.json.caption-lane.tmp"
        temporary.write_text("preserve")
        with self.assertRaisesRegex(ValueError, "temporary_file_already_exists"):
            _atomic_write(target, {"value": "blocked"})
        self.assertEqual(temporary.read_text(), "preserve")
        self.assertFalse(target.exists())

    def test_atomic_write_rejects_symlink_target(self):
        from astra_v2.caption_lane_state_reconcile import _atomic_write

        real_target = self.root / "real.json"
        real_target.write_text('{"value":"original"}')
        link_target = self.root / "linked.json"
        link_target.symlink_to(real_target)
        with self.assertRaisesRegex(ValueError, "target_must_not_be_symlink"):
            _atomic_write(link_target, {"value": "changed"})
        self.assertEqual(json.loads(real_target.read_text()), {"value": "original"})

    def test_state_writers_share_non_cancelling_workflow_concurrency_group(self):
        import re

        workflow_root = Path(__file__).resolve().parents[1] / ".github" / "workflows"
        workflows = (
            "astra-caption-lane-publish.yml",
            "astra-caption-lane-recover.yml",
            "astra-v2-publish.yml",
        )
        for workflow in workflows:
            with self.subTest(workflow=workflow):
                source = (workflow_root / workflow).read_text(encoding="utf-8")
                match = re.search(
                    r"(?ms)^concurrency:\s*\n\s+group:\s*([^\n]+)\n(?:\s+queue:\s*max\n)?\s+cancel-in-progress:\s*(true|false)",
                    source,
                )
                self.assertIsNotNone(match, "workflow must declare explicit concurrency")
                self.assertEqual(match.group(1).strip(), "astra-shared-state-writer")
                self.assertEqual(match.group(2).strip(), "false")

    def test_updates_both_ledgers_and_daily_count(self):
        result = reconcile_confirmed_caption_upload(
            state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
            upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
        self.assertEqual(result["status"], "caption_lane_publication_reconciled")
        state = json.loads(self.state_path.read_text())
        duplicate = json.loads(self.duplicate_path.read_text())
        self.assertEqual(state["day"], "2026-12-13")
        self.assertEqual(state["attempts"], 1)
        self.assertEqual(state["confirmed_today"], 1)
        self.assertEqual(state["published"]["candidate-1"]["video_id"], "abcdefghijk")
        self.assertEqual(duplicate["published"]["candidate-1"]["video_id"], "abcdefghijk")

    def test_confirmed_upload_marks_durable_attempt_ledger(self):
        ledger_path = self.root / "astra_caption_upload_attempts.json"
        ledger_path.write_text(json.dumps({
            "schema": "astra.caption.lane_upload_attempt_ledger.v1",
            "attempts": {
                "attempt-1": {
                    "attempt_id": "attempt-1",
                    "candidate_id": "candidate-1",
                    "channel_id": "UC" + "a"*22,
                    "video_sha256": "a" * 64,
                    "consumed_at": "2026-12-13T11:59:00+00:00",
                    "status": "reserved_before_upload",
                    "automatic_retry": False,
                }
            },
        }))
        result = reconcile_confirmed_caption_upload(
            state_path=self.state_path,
            duplicate_protection_path=self.duplicate_path,
            upload_result_path=self.result_path,
            upload_attempt_path=self.attempt_path,
            attempt_ledger_path=ledger_path,
            now=NOW,
        )
        ledger = json.loads(ledger_path.read_text())
        record = ledger["attempts"]["attempt-1"]
        self.assertEqual(result["status"], "caption_lane_publication_reconciled")
        self.assertEqual(record["status"], "public_upload_confirmed")
        self.assertEqual(record["video_id"], "abcdefghijk")

    def test_reconciliation_rejects_missing_durable_attempt(self):
        ledger_path = self.root / "astra_caption_upload_attempts.json"
        ledger_path.write_text(json.dumps({
            "schema": "astra.caption.lane_upload_attempt_ledger.v1",
            "attempts": {},
        }))
        with self.assertRaisesRegex(ValueError, "missing_from_durable_ledger"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path,
                duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path,
                upload_attempt_path=self.attempt_path,
                attempt_ledger_path=ledger_path,
                now=NOW,
            )

    def test_rejects_missing_upload_timestamp(self):
        data = json.loads(self.result_path.read_text())
        data.pop("uploaded_at")
        self.result_path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "timestamp_missing"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
        self.assertEqual(json.loads(self.state_path.read_text())["published"], {})
        self.assertEqual(json.loads(self.duplicate_path.read_text())["published"], {})

    def test_rejects_weak_existing_history_match(self):
        self.test_updates_both_ledgers_and_daily_count()
        duplicate = json.loads(self.duplicate_path.read_text())
        duplicate["published"]["candidate-1"]["title"] = "Different title"
        self.duplicate_path.write_text(json.dumps(duplicate))
        with self.assertRaisesRegex(ValueError, "conflicting_history"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW,
                already_reconciled_only=True)

    def test_rejects_non_rfc3339_or_timezone_naive_upload_timestamps(self):
        invalid_values = (
            "2026-12-13",
            "2026-12-13T12:00:00",
            "2026-12-13 12:00:00+00:00",
            "2026-12-13T12:00:00z",
            "2026-12-13T12:00+00:00",
        )
        for uploaded_at in invalid_values:
            with self.subTest(uploaded_at=uploaded_at):
                self.setUp()
                data = json.loads(self.result_path.read_text())
                data["uploaded_at"] = uploaded_at
                self.result_path.write_text(json.dumps(data))
                with self.assertRaisesRegex(ValueError, "timestamp_invalid"):
                    reconcile_confirmed_caption_upload(
                        state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                        upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
                self.assertEqual(json.loads(self.state_path.read_text())["published"], {})
                self.assertEqual(json.loads(self.duplicate_path.read_text())["published"], {})
                self.tearDown()

    def test_uses_ist_calendar_day_for_upload_quota_across_utc_boundary(self):
        data = json.loads(self.result_path.read_text())
        # This is the previous UTC date but already the current IST date.
        data["uploaded_at"] = "2026-12-12T20:00:00Z"
        self.result_path.write_text(json.dumps(data))
        result = reconcile_confirmed_caption_upload(
            state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
            upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
        state = json.loads(self.state_path.read_text())
        self.assertEqual(result["status"], "caption_lane_publication_reconciled")
        self.assertEqual(state["day"], "2026-12-13")
        self.assertEqual(state["attempts"], 1)
        self.assertEqual(state["confirmed_today"], 1)
        self.assertEqual(state["last_outcome"], "caption_lane_publication_confirmed")

    def test_accepts_rfc3339_utc_designator(self):
        data = json.loads(self.result_path.read_text())
        data["uploaded_at"] = "2026-12-13T12:00:00Z"
        self.result_path.write_text(json.dumps(data))
        result = reconcile_confirmed_caption_upload(
            state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
            upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
        self.assertEqual(result["status"], "caption_lane_publication_reconciled")

    def test_rejects_future_dated_upload_evidence(self):
        data = json.loads(self.result_path.read_text())
        data["uploaded_at"] = "2026-12-14T12:06:00+00:00"
        self.result_path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "timestamp_in_future"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
        self.assertEqual(json.loads(self.state_path.read_text())["published"], {})
        self.assertEqual(json.loads(self.duplicate_path.read_text())["published"], {})

    def test_historical_recovery_does_not_consume_current_day_quota(self):
        data = json.loads(self.result_path.read_text())
        data["uploaded_at"] = "2026-12-12T12:00:00+00:00"
        self.result_path.write_text(json.dumps(data))
        result = reconcile_confirmed_caption_upload(
            state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
            upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
        state = json.loads(self.state_path.read_text())
        self.assertEqual(result["status"], "caption_lane_publication_reconciled")
        self.assertEqual(state["day"], "2026-12-13")
        self.assertEqual(state["attempts"], 0)
        self.assertEqual(state["confirmed_today"], 0)
        self.assertEqual(state["last_outcome"], "caption_lane_historical_publication_reconciled")
        self.assertFalse(state["last_workflow_result"]["fresh_upload_attempted"])
        self.assertTrue(state["last_workflow_result"]["historical_publication_confirmed"])
        self.assertEqual(state["published"]["candidate-1"]["uploaded_at"], "2026-12-12T12:00:00+00:00")

    def test_idempotent_when_both_ledgers_already_match(self):
        self.test_updates_both_ledgers_and_daily_count()
        state_before = self.state_path.read_bytes()
        duplicate_before = self.duplicate_path.read_bytes()
        result = reconcile_confirmed_caption_upload(
            state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
            upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW,
            already_reconciled_only=True)
        self.assertEqual(result["status"], "already_reconciled")
        self.assertEqual(self.state_path.read_bytes(), state_before)
        self.assertEqual(self.duplicate_path.read_bytes(), duplicate_before)

    def test_already_reconciled_only_rejects_partial_or_missing_ledger_entry(self):
        with self.assertRaisesRegex(ValueError, "not_already_reconciled_in_both_ledgers"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW,
                already_reconciled_only=True)
        self.test_updates_both_ledgers_and_daily_count()
        duplicate = json.loads(self.duplicate_path.read_text())
        duplicate["published"].clear()
        self.duplicate_path.write_text(json.dumps(duplicate))
        with self.assertRaisesRegex(ValueError, "not_already_reconciled_in_both_ledgers"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW,
                already_reconciled_only=True)

    def test_repairs_after_second_atomic_ledger_write_fails(self):
        from unittest.mock import patch
        import astra_v2.caption_lane_state_reconcile as reconcile_module

        original_write = reconcile_module._atomic_write
        calls = []

        def fail_state_write(target, value):
            calls.append(Path(target))
            if Path(target) == self.state_path:
                raise OSError("simulated_state_write_failure")
            return original_write(target, value)

        with patch.object(reconcile_module, "_atomic_write", side_effect=fail_state_write):
            with self.assertRaisesRegex(OSError, "simulated_state_write_failure"):
                reconcile_module.reconcile_confirmed_caption_upload(
                    state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                    upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)

        self.assertEqual(calls, [self.duplicate_path, self.state_path])
        self.assertIn("candidate-1", json.loads(self.duplicate_path.read_text())["published"])
        self.assertNotIn("candidate-1", json.loads(self.state_path.read_text())["published"])

        repaired = reconcile_module.reconcile_confirmed_caption_upload(
            state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
            upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
        state = json.loads(self.state_path.read_text())
        self.assertEqual(repaired["status"], "caption_lane_publication_reconciled")
        self.assertEqual(state["confirmed_today"], 1)
        self.assertEqual(state["published"]["candidate-1"]["video_id"], "abcdefghijk")

    def test_repairs_partial_duplicate_ledger_write_without_double_counting(self):
        duplicate = json.loads(self.duplicate_path.read_text())
        duplicate["published"]["candidate-1"] = {
            "video_id": "abcdefghijk", "title": "A Science Short",
            "format": "short", "uploaded_at": "2026-12-13T12:00:00+00:00",
            "channel_id": "UC" + "a"*22, "content_lane": "caption_only_nonfiction",
        }
        self.duplicate_path.write_text(json.dumps(duplicate))
        result = reconcile_confirmed_caption_upload(
            state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
            upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
        state = json.loads(self.state_path.read_text())
        self.assertEqual(result["status"], "caption_lane_publication_reconciled")
        self.assertEqual(state["confirmed_today"], 1)
        self.assertEqual(state["published"]["candidate-1"]["video_id"], "abcdefghijk")

    def test_repairs_partial_state_write_without_rewriting_duplicate_history(self):
        state = json.loads(self.state_path.read_text())
        state["published"]["candidate-1"] = {
            "video_id": "abcdefghijk", "title": "A Science Short",
            "format": "short", "uploaded_at": "2026-12-13T12:00:00+00:00",
            "channel_id": "UC" + "a"*22, "content_lane": "caption_only_nonfiction",
        }
        state["day"] = "2026-12-13"
        state["attempts"] = 1
        state["confirmed_today"] = 1
        self.state_path.write_text(json.dumps(state))
        result = reconcile_confirmed_caption_upload(
            state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
            upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
        duplicate = json.loads(self.duplicate_path.read_text())
        self.assertEqual(result["status"], "caption_lane_publication_reconciled")
        self.assertEqual(duplicate["published"]["candidate-1"]["video_id"], "abcdefghijk")

    def test_rejects_missing_or_mismatched_consumed_attempt_evidence(self):
        with self.assertRaisesRegex(ValueError, "caption_upload_attempt_missing_or_invalid"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.root / "missing.json", now=NOW)
        attempt = json.loads(self.attempt_path.read_text())
        attempt["candidate_id"] = "another-candidate"
        self.attempt_path.write_text(json.dumps(attempt))
        with self.assertRaisesRegex(ValueError, "attempt_result_mismatch:candidate_id"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
        attempt["candidate_id"] = "candidate-1"
        attempt["automatic_retry"] = True
        self.attempt_path.write_text(json.dumps(attempt))
        with self.assertRaisesRegex(ValueError, "attempt_not_consumed_or_retryable"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)

    def test_rejects_non_public_or_unconfirmed_upload(self):
        data = json.loads(self.result_path.read_text())
        data["privacy_status"] = "private"
        self.result_path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "not_confirmed_public"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)

    def test_rejects_public_but_unprocessed_upload(self):
        data = json.loads(self.result_path.read_text())
        data["upload_status"] = "uploaded"
        self.result_path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "not_confirmed_public"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)

    def test_rejects_retry_enabled_or_malformed_channel_identity(self):
        for changes, expected in (
            ({"automatic_retry": True}, "not_confirmed_public"),
            ({"channel_id": "wrong"}, "channel_id_invalid"),
            ({"video_id": "bad"}, "video_id_invalid"),
        ):
            with self.subTest(changes=changes):
                data = json.loads(self.result_path.read_text())
                data.update(changes)
                self.result_path.write_text(json.dumps(data))
                attempt = json.loads(self.attempt_path.read_text())
                if "channel_id" in changes:
                    attempt["channel_id"] = changes["channel_id"]
                    self.attempt_path.write_text(json.dumps(attempt))
                with self.assertRaisesRegex(ValueError, expected):
                    reconcile_confirmed_caption_upload(
                        state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                        upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
                self.tearDown()
                self.setUp()

    def test_rejects_malformed_durable_state_counters_and_day(self):
        cases = (
            ({"attempts": -1}, "counter_invalid:attempts"),
            ({"confirmed_today": "1"}, "counter_invalid:confirmed_today"),
            ({"attempts": 0, "confirmed_today": 1}, "confirmed_exceeds_attempts"),
            ({"day": "not-a-date"}, "day_invalid"),
        )
        for changes, expected in cases:
            with self.subTest(changes=changes):
                state = json.loads(self.state_path.read_text())
                state.update(changes)
                self.state_path.write_text(json.dumps(state))
                with self.assertRaisesRegex(ValueError, expected):
                    reconcile_confirmed_caption_upload(
                        state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                        upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
                self.setUp()

    def test_rejects_existing_history_with_wrong_channel_or_lane(self):
        for changes in (
            {"channel_id": "UC" + "b" * 22},
            {"content_lane": "studio_fiction"},
        ):
            with self.subTest(changes=changes):
                duplicate = json.loads(self.duplicate_path.read_text())
                duplicate["published"]["candidate-1"] = {
                    "video_id": "abcdefghijk",
                    "channel_id": "UC" + "a" * 22,
                    "content_lane": "caption_only_nonfiction",
                }
                duplicate["published"]["candidate-1"].update(changes)
                self.duplicate_path.write_text(json.dumps(duplicate))
                with self.assertRaisesRegex(ValueError, "conflicting_history"):
                    reconcile_confirmed_caption_upload(
                        state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                        upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
                self.setUp()

    def test_rejects_existing_candidate_conflict(self):
        state = json.loads(self.state_path.read_text())
        state["published"]["candidate-1"] = {"video_id": "other_video"}
        self.state_path.write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError, "conflicting_history"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)

    def test_already_reconciled_fast_path_still_validates_upload_timestamp(self):
        self.test_updates_both_ledgers_and_daily_count()
        data = json.loads(self.result_path.read_text())
        data["uploaded_at"] = "not-a-timestamp"
        self.result_path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "timestamp_invalid"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW,
                already_reconciled_only=True)
        data["uploaded_at"] = "2026-12-14T12:06:00+00:00"
        self.result_path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "timestamp_in_future"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW,
                already_reconciled_only=True)

    def test_already_reconciled_fast_path_rejects_video_id_owned_by_another_candidate(self):
        self.test_updates_both_ledgers_and_daily_count()
        state = json.loads(self.state_path.read_text())
        duplicate = json.loads(self.duplicate_path.read_text())
        state["published"]["other-candidate"] = {
            "video_id": "abcdefghijk", "channel_id": "UC" + "a"*22,
            "content_lane": "caption_only_nonfiction", "title": "Other",
            "format": "short", "uploaded_at": "2026-12-13T12:00:00+00:00",
        }
        state["day"] = "2026-12-13"
        self.state_path.write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError, "video_id_already_in_state_ledger"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW,
                already_reconciled_only=True)

    def test_rejects_malformed_existing_ledger_rows(self):
        for ledger_name in ("state", "duplicate"):
            for malformed in ({}, "not-an-object", {"title": "missing video id"}):
                with self.subTest(ledger=ledger_name, malformed=malformed):
                    self.setUp()
                    ledger_path = self.state_path if ledger_name == "state" else self.duplicate_path
                    ledger = json.loads(ledger_path.read_text())
                    ledger["published"]["corrupt-row"] = malformed
                    ledger_path.write_text(json.dumps(ledger))
                    expected = "caption_upload_" + ledger_name + "_ledger_entry_invalid"
                    with self.assertRaisesRegex(ValueError, expected):
                        reconcile_confirmed_caption_upload(
                            state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                            upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)
                    self.tearDown()

    def test_rejects_duplicate_video_id(self):
        duplicate = json.loads(self.duplicate_path.read_text())
        duplicate["published"]["old"] = {"video_id": "abcdefghijk"}
        self.duplicate_path.write_text(json.dumps(duplicate))
        with self.assertRaisesRegex(ValueError, "video_id_already"):
            reconcile_confirmed_caption_upload(
                state_path=self.state_path, duplicate_protection_path=self.duplicate_path,
                upload_result_path=self.result_path, upload_attempt_path=self.attempt_path, now=NOW)


if __name__ == "__main__":
    unittest.main()
