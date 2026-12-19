"""Fail-closed validator for immutable serial-journal artifact handoffs.

This module validates metadata shape only. GitHub API provenance and artifact
digest must be independently verified by the calling workflow.
"""
from __future__ import annotations

import hashlib
import json
import re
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
