from datetime import datetime, timedelta, timezone

import unittest

from astra_v2.caption_lane_serial_handoff import (
    SCHEMA, canonical_journal_digest, validate_handoff,
    validate_just_in_time_candidate,
)
from astra_v2.caption_lane_serial_journal import (
    SCHEMA as JOURNAL_SCHEMA, append_journal_event,
)


def valid_handoff():
    journal = {
        "schema": JOURNAL_SCHEMA,
        "initial_state_commit": "a" * 40,
        "events": [],
    }
    return {
        "schema": SCHEMA,
        "execution_mode": "dry_run",
        "source": {
            "repository": "lokeshpuri9779-alt/media-utils",
            "branch": "main",
            "workflow_path": ".github/workflows/astra-caption-nine-lane-coordinator.yml",
            "run_id": 12345,
            "run_status": "completed",
            "run_conclusion": "success",
            "head_sha": "b" * 40,
            "artifact_id": 67890,
            "artifact_name": "astra-caption-serial-journal-12345",
            "artifact_digest": "c" * 64,
        },
        "journal": journal,
        "journal_digest": canonical_journal_digest(journal),
    }


def valid_jit_inputs(now=None):
    now = now or datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
    journal = {
        "schema": JOURNAL_SCHEMA,
        "initial_state_commit": "a" * 40,
        "events": [],
    }
    fresh = {
        "schema": "astra.caption.lane_fresh_preflight.v1",
        "candidate_id": "candidate-1",
        "authorization_verified": True,
        "authorization_expires_at": (now + timedelta(minutes=10)).isoformat(),
        "snapshot": {
            "source_branch": "astra-state",
            "source_commit": "a" * 40,
            "fetched_at": (now - timedelta(seconds=30)).isoformat(),
            "age_seconds": 30,
            "sha256": "b" * 64,
        },
        "projection_sha256": "c" * 64,
        "admission": {"admission_preflight": "pass"},
        "fresh_duplicate_history_checked": True,
        "fresh_internal_daily_quota_and_spacing_checked": True,
        "external_platform_quota_checked": False,
        "external_platform_duplicate_check_required": True,
        "publisher_eligibility_granted": False,
        "queue_written": False,
        "published": False,
    }
    candidate = {
        "candidate_id": "candidate-1",
        "content_type": "brain_puzzle",
    }
    return journal, fresh, candidate, now


class CaptionLaneSerialHandoffTests(unittest.TestCase):
    def test_valid_immutable_handoff_is_metadata_only(self):
        result = validate_handoff(valid_handoff())
        self.assertEqual(result["source_run_id"], 12345)
        self.assertEqual(result["journal_event_count"], 0)
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])

    def test_rejects_live_mode(self):
        handoff = valid_handoff()
        handoff["execution_mode"] = "live"
        with self.assertRaisesRegex(ValueError, "live_mode_forbidden"):
            validate_handoff(handoff)

    def test_rejects_wrong_repository_branch_or_workflow(self):
        for field, value in (("repository", "attacker/fork"),
                             ("branch", "feature"),
                             ("workflow_path", ".github/workflows/other.yml")):
            handoff = valid_handoff()
            handoff["source"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_handoff(handoff)

    def test_rejects_untrusted_run_state(self):
        handoff = valid_handoff()
        handoff["source"]["run_conclusion"] = "failure"
        with self.assertRaisesRegex(ValueError, "not_successful"):
            validate_handoff(handoff)

    def test_rejects_artifact_identity_and_digest_mismatch(self):
        handoff = valid_handoff()
        handoff["source"]["artifact_name"] = "other"
        with self.assertRaisesRegex(ValueError, "artifact_name_invalid"):
            validate_handoff(handoff)
        handoff = valid_handoff()
        handoff["source"]["artifact_digest"] = "bad"
        with self.assertRaisesRegex(ValueError, "artifact_digest_invalid"):
            validate_handoff(handoff)

    def test_rejects_modified_journal(self):
        handoff = valid_handoff()
        handoff["journal"]["initial_state_commit"] = "d" * 40
        with self.assertRaisesRegex(ValueError, "digest_mismatch"):
            validate_handoff(handoff)

    def test_just_in_time_gate_accepts_only_next_lane_and_latest_state(self):
        journal, fresh, candidate, now = valid_jit_inputs()
        result = validate_just_in_time_candidate(
            journal, fresh, candidate, now=now)
        self.assertEqual(result["status"], "ready_for_separate_local_platform_observer")
        self.assertEqual(result["lane"], "brain_puzzle")
        self.assertEqual(result["candidate_id"], "candidate-1")
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["journal_written"])
        self.assertFalse(result["upload_called"])

    def test_just_in_time_gate_rejects_wrong_lane(self):
        journal, fresh, candidate, now = valid_jit_inputs()
        candidate["content_type"] = "science_explained"
        with self.assertRaisesRegex(ValueError, "candidate_lane_not_next"):
            validate_just_in_time_candidate(journal, fresh, candidate, now=now)

    def test_just_in_time_gate_rejects_snapshot_not_bound_to_journal(self):
        journal, fresh, candidate, now = valid_jit_inputs()
        fresh["snapshot"]["source_commit"] = "d" * 40
        with self.assertRaisesRegex(ValueError, "state_commit_stale_or_ahead"):
            validate_just_in_time_candidate(journal, fresh, candidate, now=now)

    def test_just_in_time_gate_rejects_stale_snapshot(self):
        journal, fresh, candidate, now = valid_jit_inputs()
        fresh["snapshot"]["fetched_at"] = (now - timedelta(minutes=6)).isoformat()
        fresh["snapshot"]["age_seconds"] = 360
        with self.assertRaisesRegex(ValueError, "snapshot_stale"):
            validate_just_in_time_candidate(journal, fresh, candidate, now=now)

    def test_just_in_time_gate_rejects_candidate_already_in_journal(self):
        journal, fresh, candidate, now = valid_jit_inputs()
        journal = append_journal_event(
            journal, event="item_accepted", lane="brain_puzzle",
            candidate_id="candidate-1")
        journal = append_journal_event(
            journal, event="upload_attempt_consumed", lane="brain_puzzle",
            candidate_id="candidate-1")
        journal = append_journal_event(
            journal, event="public_processed_confirmed", lane="brain_puzzle",
            candidate_id="candidate-1", video_id="abcdefghijk",
            privacy_status="public", processing_status="processed")
        journal = append_journal_event(
            journal, event="state_reconciliation_confirmed", lane="brain_puzzle",
            candidate_id="candidate-1", state_commit_before="a" * 40,
            state_commit_after="d" * 40)
        fresh["snapshot"]["source_commit"] = "d" * 40
        candidate["content_type"] = "science_explained"
        with self.assertRaisesRegex(ValueError, "candidate_already_in_journal"):
            validate_just_in_time_candidate(journal, fresh, candidate, now=now)

    def test_just_in_time_gate_rejects_expired_release_authorization(self):
        journal, fresh, candidate, now = valid_jit_inputs()
        fresh["authorization_expires_at"] = (now - timedelta(seconds=1)).isoformat()
        with self.assertRaisesRegex(ValueError, "release_authorization_expired"):
            validate_just_in_time_candidate(journal, fresh, candidate, now=now)

    def test_just_in_time_gate_requires_passed_admission(self):
        journal, fresh, candidate, now = valid_jit_inputs()
        fresh["admission"]["admission_preflight"] = "blocked"
        with self.assertRaisesRegex(ValueError, "admission_preflight_not_passed"):
            validate_just_in_time_candidate(journal, fresh, candidate, now=now)

    def test_just_in_time_gate_rejects_claimed_external_check_or_write(self):
        journal, fresh, candidate, now = valid_jit_inputs()
        fresh["external_platform_quota_checked"] = True
        with self.assertRaisesRegex(ValueError, "must_not_claim_external_platform_check"):
            validate_just_in_time_candidate(journal, fresh, candidate, now=now)
        journal, fresh, candidate, now = valid_jit_inputs()
        fresh["queue_written"] = True
        with self.assertRaisesRegex(ValueError, "must_remain_read_only"):
            validate_just_in_time_candidate(journal, fresh, candidate, now=now)


if __name__ == "__main__":
    unittest.main()
