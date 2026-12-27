"""Fail-closed validator for immutable serial-journal artifact handoffs.

This module validates metadata shape only. GitHub API provenance and artifact
digest must be independently verified by the calling workflow.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

SCHEMA = "astra.caption.serial_journal_handoff.v1"
REPOSITORY = "lokeshpuri9779-alt/media-utils"
BRANCH = "main"
WORKFLOW_PATH = ".github/workflows/astra-caption-nine-lane-coordinator.yml"
_SHA = re.compile(r"[0-9a-f]{64}")
_COMMIT = re.compile(r"[0-9a-f]{40}")


def canonical_journal_digest(journal: dict[str, Any]) -> str:
    payload = json.dumps(journal, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_handoff(handoff: dict[str, Any], *, expected_repository: str = REPOSITORY) -> dict[str, Any]:
    if not isinstance(handoff, dict) or handoff.get("schema") != SCHEMA:
        raise ValueError("serial_handoff_schema_invalid")
    if handoff.get("execution_mode") != "dry_run":
        raise ValueError("serial_handoff_live_mode_forbidden")
    source = handoff.get("source")
    if not isinstance(source, dict):
        raise ValueError("serial_handoff_source_invalid")
    if source.get("repository") != expected_repository or source.get("branch") != BRANCH:
        raise ValueError("serial_handoff_repository_or_branch_invalid")
    if source.get("workflow_path") != WORKFLOW_PATH:
        raise ValueError("serial_handoff_workflow_invalid")
    run_id = source.get("run_id")
    artifact_id = source.get("artifact_id")
    if not isinstance(run_id, int) or isinstance(run_id, bool) or run_id <= 0:
        raise ValueError("serial_handoff_run_id_invalid")
    if not isinstance(artifact_id, int) or isinstance(artifact_id, bool) or artifact_id <= 0:
        raise ValueError("serial_handoff_artifact_id_invalid")
    if source.get("run_status") != "completed" or source.get("run_conclusion") != "success":
        raise ValueError("serial_handoff_source_run_not_successful")
    head_sha = source.get("head_sha")
    if not isinstance(head_sha, str) or not _COMMIT.fullmatch(head_sha):
        raise ValueError("serial_handoff_head_sha_invalid")
    expected_name = f"astra-caption-serial-journal-{run_id}"
    if source.get("artifact_name") != expected_name:
        raise ValueError("serial_handoff_artifact_name_invalid")
    artifact_digest = source.get("artifact_digest")
    if not isinstance(artifact_digest, str) or not _SHA.fullmatch(artifact_digest):
        raise ValueError("serial_handoff_artifact_digest_invalid")
    journal = handoff.get("journal")
    if not isinstance(journal, dict):
        raise ValueError("serial_handoff_journal_invalid")
    from astra_v2.caption_lane_serial_journal import validate_serial_journal
    journal_result = validate_serial_journal(journal)
    if handoff.get("journal_digest") != canonical_journal_digest(journal):
        raise ValueError("serial_handoff_journal_digest_mismatch")
    return {
        "schema": SCHEMA,
        "source_run_id": run_id,
        "source_artifact_id": artifact_id,
        "source_head_sha": head_sha,
        "artifact_name": expected_name,
        "artifact_digest": artifact_digest,
        "journal_digest": handoff["journal_digest"],
        "journal_event_count": journal_result["event_count"],
        "completed_lanes": journal_result["completed_lanes"],
        "publication_authorized": False,
        "upload_called": False,
    }


def _aware_timestamp(value: Any, label: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(label + "_invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError) as exc:
        raise ValueError(label + "_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(label + "_timezone_required")
    return parsed.astimezone(timezone.utc)


def validate_just_in_time_candidate(
    journal: dict[str, Any],
    fresh_preflight: dict[str, Any],
    candidate: dict[str, Any],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Bind one lane's fresh preflight to the journal's latest reconciled state.

    This is a local, read-only gate before the platform observer and separate
    human signer. It never accepts a presealed later-lane snapshot, writes the
    journal, grants publication eligibility, or invokes an upload.
    """
    from astra_v2.caption_lane_batch_state import LANES
    from astra_v2.caption_lane_serial_journal import validate_serial_journal

    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("serial_jit_now_must_be_timezone_aware")
    now = now.astimezone(timezone.utc)
    state = validate_serial_journal(journal)
    if state["stopped_items"]:
        raise ValueError("serial_jit_blocked_stopped_item")
    if state["active_items"]:
        raise ValueError("serial_jit_active_item_must_be_resolved_first")
    index = len(state["completed_lanes"])
    if index >= len(LANES):
        raise ValueError("serial_jit_all_lanes_already_reconciled")
    expected_lane = LANES[index]

    if not isinstance(candidate, dict):
        raise ValueError("serial_jit_candidate_invalid")
    candidate_id = candidate.get("candidate_id")
    lane = candidate.get("content_type")
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        raise ValueError("serial_jit_candidate_id_invalid")
    if any(event.get("candidate_id") == candidate_id for event in journal["events"]):
        raise ValueError("serial_jit_candidate_already_in_journal")
    if lane != expected_lane:
        raise ValueError("serial_jit_candidate_lane_not_next")
    if not isinstance(fresh_preflight, dict):
        raise ValueError("serial_jit_fresh_preflight_invalid")
    if fresh_preflight.get("schema") != "astra.caption.lane_fresh_preflight.v1":
        raise ValueError("serial_jit_fresh_preflight_schema_invalid")
    if fresh_preflight.get("candidate_id") != candidate_id:
        raise ValueError("serial_jit_candidate_binding_mismatch")
    if fresh_preflight.get("authorization_verified") is not True:
        raise ValueError("serial_jit_release_authorization_not_verified")
    snapshot = fresh_preflight.get("snapshot")
    if not isinstance(snapshot, dict) or snapshot.get("source_branch") != "astra-state":
        raise ValueError("serial_jit_state_snapshot_invalid")
    source_commit = snapshot.get("source_commit")
    if not isinstance(source_commit, str) or not _COMMIT.fullmatch(source_commit):
        raise ValueError("serial_jit_state_commit_invalid")
    if source_commit != state["current_state_commit"]:
        raise ValueError("serial_jit_state_commit_stale_or_ahead")
    fetched_at = _aware_timestamp(snapshot.get("fetched_at"), "serial_jit_snapshot_fetched_at")
    age = now - fetched_at
    if age < timedelta(seconds=-60):
        raise ValueError("serial_jit_snapshot_from_future")
    if age > timedelta(minutes=5):
        raise ValueError("serial_jit_snapshot_stale")
    reported_age = snapshot.get("age_seconds")
    if (not isinstance(reported_age, int) or isinstance(reported_age, bool)
            or reported_age < 0 or reported_age > 300
            or reported_age > int(max(0, age.total_seconds())) + 2):
        raise ValueError("serial_jit_snapshot_age_mismatch")
    if not isinstance(snapshot.get("sha256"), str) or not _SHA.fullmatch(snapshot["sha256"]):
        raise ValueError("serial_jit_snapshot_digest_invalid")
    if not isinstance(fresh_preflight.get("projection_sha256"), str) or not _SHA.fullmatch(fresh_preflight["projection_sha256"]):
        raise ValueError("serial_jit_projection_digest_invalid")
    if fresh_preflight.get("fresh_duplicate_history_checked") is not True:
        raise ValueError("serial_jit_fresh_duplicate_check_missing")
    if fresh_preflight.get("fresh_internal_daily_quota_and_spacing_checked") is not True:
        raise ValueError("serial_jit_internal_quota_check_missing")
    if fresh_preflight.get("external_platform_quota_checked") is not False:
        raise ValueError("serial_jit_preflight_must_not_claim_external_platform_check")
    if fresh_preflight.get("external_platform_duplicate_check_required") is not True:
        raise ValueError("serial_jit_external_duplicate_check_required")
    admission = fresh_preflight.get("admission")
    if not isinstance(admission, dict) or admission.get("admission_preflight") != "pass":
        raise ValueError("serial_jit_admission_preflight_not_passed")
    if fresh_preflight.get("publisher_eligibility_granted") is not False:
        raise ValueError("serial_jit_preflight_must_not_grant_publisher_eligibility")
    if fresh_preflight.get("queue_written") is not False or fresh_preflight.get("published") is not False:
        raise ValueError("serial_jit_fresh_preflight_must_remain_read_only")
    authorization_expires = _aware_timestamp(
        fresh_preflight.get("authorization_expires_at"),
        "serial_jit_authorization_expires_at",
    )
    if authorization_expires <= now:
        raise ValueError("serial_jit_release_authorization_expired")
    return {
        "schema": "astra.caption.serial_jit_candidate_gate.v1",
        "status": "ready_for_separate_local_platform_observer",
        "lane": expected_lane,
        "candidate_id": candidate_id,
        "state_commit": source_commit,
        "completed_lanes": state["completed_lanes"],
        "platform_observer_required": True,
        "independent_human_publish_signer_required": True,
        "publication_authorized": False,
        "journal_written": False,
        "upload_called": False,
    }



def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate one lane against the latest reconciled state; no upload or journal write."
    )
    parser.add_argument("--journal", required=True)
    parser.add_argument("--fresh-preflight", required=True)
    parser.add_argument("--candidate", required=True)
    args = parser.parse_args(argv)
    try:
        journal = json.loads(Path(args.journal).read_text(encoding="utf-8"))
        fresh = json.loads(Path(args.fresh_preflight).read_text(encoding="utf-8"))
        candidate = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
        result = validate_just_in_time_candidate(journal, fresh, candidate)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
