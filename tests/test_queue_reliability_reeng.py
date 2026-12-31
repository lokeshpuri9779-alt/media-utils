"""Queue reliability: TTL + dead-letter routing and reservation durability.

Contract under test: expiry/indeterminacy NEVER makes an upload retryable.
Dead-lettered content IDs stay duplicate-blocked until manual reconciliation.
"""
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

from astra_v2.adaptive_queue import Queue
from astra_v2.control import (
    begin_upload_attempt, indeterminate_reservations, mark_upload_attempt,
    persist_state_verified, read_state_strict, state_for_day, sweep_stale_jobs,
    write_json,
)
from astra_v2.run import reconcile

NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)


def fresh_state():
    return state_for_day(None, NOW)


class ReservationLedgerTests(unittest.TestCase):
    def test_begin_attempt_stamps_expiry_and_ledger(self):
        state = fresh_state()
        attempt = begin_upload_attempt(state, "cid-1", {"title": "T"},
                                       now=NOW, ttl_seconds=3600)
        reservation = state["reserved"]["cid-1"]
        self.assertEqual(reservation["result"], "transfer_pending")
        self.assertEqual(reservation["attempt_id"], attempt)
        self.assertEqual(reservation["expires_at"],
                         (NOW + timedelta(hours=1)).isoformat())
        self.assertEqual(state["attempt_ledger"][0]["outcome"], "transfer_pending")
        self.assertEqual(indeterminate_reservations(state), ["cid-1"])

    def test_begin_attempt_refuses_duplicate_or_dead_lettered(self):
        state = fresh_state()
        begin_upload_attempt(state, "cid-1", {}, now=NOW)
        with self.assertRaises(RuntimeError):
            begin_upload_attempt(state, "cid-1", {}, now=NOW)
        state["dead_letter"]["pending:v1"] = {"content_id": "cid-2"}
        with self.assertRaises(RuntimeError):
            begin_upload_attempt(state, "cid-2", {}, now=NOW)

    def test_persist_verified_round_trip_and_mismatch_fails_closed(self):
        state = fresh_state()
        attempt = begin_upload_attempt(state, "cid-1", {"title": "T"}, now=NOW)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            restored = persist_state_verified(path, state, content_id="cid-1",
                                              attempt_id=attempt)
            self.assertEqual(restored["reserved"]["cid-1"]["attempt_id"], attempt)
            self.assertEqual(read_state_strict(path)["attempt_ledger"][0]["attempt_id"],
                             attempt)
            # A reservation that is not on disk must raise before upload.
            with self.assertRaises(RuntimeError):
                persist_state_verified(path, state, content_id="cid-absent",
                                       attempt_id=attempt)
            with self.assertRaises(RuntimeError):
                persist_state_verified(path, state, content_id="cid-1",
                                       attempt_id="wrong-attempt")

    def test_mark_indeterminate_dead_letters_and_keeps_tombstone(self):
        state = fresh_state()
        attempt = begin_upload_attempt(state, "cid-1", {"title": "T"}, now=NOW)
        self.assertTrue(mark_upload_attempt(state, attempt, "indeterminate",
                                            now=NOW, reason="connection reset"))
        self.assertIn("cid-1", state["reserved"])  # tombstone retained
        entry = state["dead_letter"]["reserved:cid-1"]
        self.assertEqual(entry["reason"], "upload_indeterminate")
        self.assertFalse(entry["auto_retry"])
        self.assertTrue(entry["requires_manual_reconciliation"])
        self.assertEqual(state["attempt_ledger"][0]["outcome"], "indeterminate")
        with self.assertRaises(RuntimeError):  # never auto-retry
            begin_upload_attempt(state, "cid-1", {}, now=NOW + timedelta(days=30))

    def test_mark_accepted_does_not_dead_letter(self):
        state = fresh_state()
        attempt = begin_upload_attempt(state, "cid-1", {}, now=NOW)
        mark_upload_attempt(state, attempt, "accepted", now=NOW, video_id="v1")
        self.assertEqual(state["reserved"]["cid-1"]["result"], "accepted")
        self.assertEqual(state["dead_letter"], {})


class SweepStaleJobsTests(unittest.TestCase):
    def test_expired_reservation_dead_lettered_not_requeued(self):
        state = fresh_state()
        begin_upload_attempt(state, "cid-1", {"title": "T"}, now=NOW,
                             ttl_seconds=3600)
        created = sweep_stale_jobs(state, now=NOW + timedelta(hours=2))
        self.assertEqual(created, ["reserved:cid-1"])
        self.assertEqual(state["reserved"]["cid-1"]["result"],
                         "indeterminate_dead_lettered")
        entry = state["dead_letter"]["reserved:cid-1"]
        self.assertEqual(entry["reason"], "reservation_expired_outcome_unknown")
        self.assertFalse(entry["auto_retry"])
        # Idempotent: a second sweep creates nothing and keeps first record.
        self.assertEqual(sweep_stale_jobs(state, now=NOW + timedelta(days=9)), [])
        self.assertEqual(state["dead_letter"]["reserved:cid-1"]["dead_lettered_at"],
                         entry["dead_lettered_at"])
        with self.assertRaises(RuntimeError):
            begin_upload_attempt(state, "cid-1", {}, now=NOW + timedelta(days=9))

    def test_fresh_reservation_untouched(self):
        state = fresh_state()
        begin_upload_attempt(state, "cid-1", {}, now=NOW, ttl_seconds=3600)
        self.assertEqual(sweep_stale_jobs(state, now=NOW + timedelta(minutes=5)), [])
        self.assertEqual(state["reserved"]["cid-1"]["result"], "transfer_pending")

    def test_legacy_reservation_without_timestamp_fails_closed(self):
        state = fresh_state()
        state["reserved"]["legacy"] = {"title": "old", "result": "transfer_pending"}
        created = sweep_stale_jobs(state, now=NOW)
        self.assertEqual(created, ["reserved:legacy"])
        self.assertEqual(state["dead_letter"]["reserved:legacy"]["reason"],
                         "reservation_timestamp_missing_or_invalid")
        self.assertIn("legacy", state["reserved"])

    def test_legacy_reservation_uses_at_plus_ttl(self):
        state = fresh_state()
        state["reserved"]["legacy"] = {
            "at": (NOW - timedelta(hours=7)).isoformat(),
            "result": "transfer_pending"}
        self.assertEqual(sweep_stale_jobs(state, now=NOW), ["reserved:legacy"])

    def test_published_or_pending_reservation_not_swept(self):
        state = fresh_state()
        begin_upload_attempt(state, "cid-1", {}, now=NOW, ttl_seconds=60)
        state["pending"]["v1"] = {"content_id": "cid-1",
                                  "uploaded_at": NOW.isoformat()}
        self.assertEqual(sweep_stale_jobs(state, now=NOW + timedelta(hours=2),
                                          include_pending=False), [])

    def test_expired_pending_moves_to_dead_letter_with_record(self):
        state = fresh_state()
        state["reserved"]["cid-1"] = {"result": "accepted", "at": NOW.isoformat()}
        state["pending"]["v1"] = {
            "content_id": "cid-1", "title": "T",
            "uploaded_at": (NOW - timedelta(hours=100)).isoformat()}
        created = sweep_stale_jobs(state, now=NOW)
        self.assertIn("pending:v1", created)
        self.assertNotIn("v1", state["pending"])
        entry = state["dead_letter"]["pending:v1"]
        self.assertEqual(entry["reason"], "pending_confirmation_expired")
        self.assertEqual(entry["record"]["title"], "T")
        self.assertFalse(entry["auto_retry"])

    def test_fresh_pending_and_needs_review_expiry(self):
        state = fresh_state()
        state["pending"]["v1"] = {"content_id": "cid-1",
                                  "uploaded_at": NOW.isoformat()}
        state["needs_review"]["v2"] = {
            "content_id": "cid-2",
            "observed_at": (NOW - timedelta(hours=100)).isoformat()}
        created = sweep_stale_jobs(state, now=NOW)
        self.assertEqual(created, ["needs_review:v2"])
        self.assertIn("v1", state["pending"])
        self.assertNotIn("v2", state["needs_review"])

    def test_malformed_pending_dead_lettered(self):
        state = fresh_state()
        state["pending"]["v1"] = "corrupt"
        self.assertEqual(sweep_stale_jobs(state, now=NOW), ["pending:v1"])
        self.assertEqual(state["pending"], {})

    def test_malformed_bucket_fails_closed_on_strict_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            write_json(path, {"version": 2, "reserved": ["cid-1"]})
            with self.assertRaises(RuntimeError):
                read_state_strict(path)


class ReconcileDeadLetterTests(unittest.TestCase):
    def test_failed_processing_dead_letters_and_keeps_needs_review(self):
        state = fresh_state()
        state["pending"]["v1"] = {"content_id": "cid-1", "title": "T",
                                  "uploaded_at": NOW.isoformat()}
        youtube = Mock()
        youtube.status.return_value = {"privacyStatus": "private",
                                       "uploadStatus": "failed"}
        self.assertEqual(reconcile(youtube, state), [])
        self.assertEqual(state["pending"], {})
        self.assertIn("v1", state["needs_review"])
        entry = state["dead_letter"]["pending:v1"]
        self.assertEqual(entry["reason"],
                         "video_not_public_or_processing_failed")
        self.assertEqual(entry["content_id"], "cid-1")
        self.assertFalse(entry["auto_retry"])


class AdaptiveQueueTtlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.queue = Queue(Path(self.temp.name) / "queue.sqlite")

    def tearDown(self):
        self.temp.cleanup()

    def add(self, content_id="one", **kwargs):
        self.queue.enqueue(content_id, "file:///video.mp4", "hash",
                           "approved", "qa", **kwargs)

    def test_ready_ttl_expired_is_dead_lettered_not_claimed(self):
        self.add(now=100, ttl_seconds=50)
        self.assertIsNone(self.queue.claim(now=200))
        self.assertEqual(self.queue.status("one"), "dead_letter")
        letters = self.queue.dead_letters()
        self.assertEqual(letters[0]["reason"], "ready_ttl_expired")
        self.assertFalse(letters[0]["auto_retry"])

    def test_fresh_ready_claimed_with_expiry_and_attempt_count(self):
        self.add(now=100, ttl_seconds=5000)
        claimed = self.queue.claim(now=200, lease_seconds=60)
        self.assertEqual(claimed["content_id"], "one")
        self.assertEqual(claimed["expires_at"], 5100)

    def test_expired_lease_swept_to_dead_letter_never_requeued(self):
        self.add(now=100, ttl_seconds=5000)
        self.queue.claim(now=100, lease_seconds=10)
        self.assertEqual(self.queue.expired(now=200), ["one"])
        routed = self.queue.sweep_expired(now=200)
        self.assertEqual(routed, [{"content_id": "one",
                                   "reason": "reservation_expired_outcome_unknown"}])
        self.assertEqual(self.queue.status("one"), "dead_letter")
        self.assertIsNone(self.queue.claim(now=201))
        self.assertEqual(self.queue.sweep_expired(now=202), [])  # idempotent

    def test_legacy_database_is_migrated_in_place(self):
        path = Path(self.temp.name) / "legacy.sqlite"
        db = sqlite3.connect(path)
        db.execute("""CREATE TABLE packages (
            content_id TEXT PRIMARY KEY, artifact_uri TEXT NOT NULL,
            sha256 TEXT NOT NULL, approval_digest TEXT NOT NULL,
            qa_digest TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ready',
            lease_token TEXT, lease_until REAL, video_id TEXT UNIQUE)""")
        db.execute("INSERT INTO packages VALUES ('old','file:///v.mp4','h','a','q',"
                   "'ready',NULL,NULL,NULL)")
        db.commit()
        db.close()
        queue = Queue(path)  # migration adds TTL/DLQ columns
        claimed = queue.claim(now=100)  # legacy row has no expiry: claimable
        self.assertEqual(claimed["content_id"], "old")
        queue.enqueue("new", "file:///v.mp4", "h", "a", "q",
                      now=100, ttl_seconds=10)
        self.assertIsNone(queue.claim(now=200))
        self.assertEqual(queue.status("new"), "dead_letter")

    def test_synchronous_full_for_reservation_durability(self):
        with self.queue._db() as db:
            # 2 == FULL
            self.assertEqual(db.execute("PRAGMA synchronous").fetchone()[0], 2)


class RuntimeCheckpointTtlTests(unittest.TestCase):
    def test_checkpoint_expiry_dead_letters(self):
        from runtime_state import checkpoint, default_state, expire_checkpoints
        state = checkpoint(default_state(), "job-1", {"stage": "render"},
                           now=NOW, ttl_seconds=3600)
        state, routed = expire_checkpoints(state, now=NOW + timedelta(minutes=5))
        self.assertEqual(routed, [])
        state, routed = expire_checkpoints(state, now=NOW + timedelta(hours=2))
        self.assertEqual(routed, ["job-1"])
        self.assertEqual(state["checkpoints"], {})
        self.assertEqual(state["dead_letter"]["job-1"]["reason"],
                         "checkpoint_ttl_expired")
        self.assertFalse(state["dead_letter"]["job-1"]["auto_retry"])

    def test_legacy_checkpoint_without_timestamp_fails_closed(self):
        from runtime_state import default_state, expire_checkpoints
        state = default_state()
        state["checkpoints"]["job-old"] = {"stage": "render"}
        state, routed = expire_checkpoints(state, now=NOW)
        self.assertEqual(routed, ["job-old"])
        self.assertEqual(state["dead_letter"]["job-old"]["reason"],
                         "checkpoint_timestamp_missing_or_invalid")

    def test_non_object_state_file_fails_closed(self):
        from runtime_state import load
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.write_text(json.dumps(["not", "an", "object"]))
            loaded = load(path)
            self.assertIsNone(loaded["active_route"])
            self.assertEqual(loaded["recovery"], "non_object_state_fail_closed")


if __name__ == "__main__":
    unittest.main()
