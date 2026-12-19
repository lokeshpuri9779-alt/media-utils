"""Validate a single-event journal pull request against its exact base."""
from __future__ import annotations
import re
from typing import Any
from astra_v2.caption_lane_serial_journal import validate_serial_journal
from astra_v2.caption_lane_serial_handoff import canonical_journal_digest

_BASE_SHA = re.compile(r"[0-9a-f]{40}")
_BRANCH = re.compile(r"astra-journal-proposal/[0-9a-f]{12}-[0-9a-f]{16}")
_PATH = "serial-journal.json"


def validate_journal_pr_change(
    base_journal: dict[str, Any],
    proposed_journal: dict[str, Any],
    *,
    expected_base_sha: str,
    actual_base_sha: str,
    head_ref: str,
    changed_paths: list[str],
) -> dict[str, Any]:
    """Require an exact one-event append to the unchanged protected base."""
    if not isinstance(expected_base_sha, str) or not _BASE_SHA.fullmatch(expected_base_sha):
        raise ValueError("journal_pr_expected_base_sha_invalid")
    if not isinstance(actual_base_sha, str) or not _BASE_SHA.fullmatch(actual_base_sha):
        raise ValueError("journal_pr_actual_base_sha_invalid")
    if expected_base_sha != actual_base_sha:
        raise ValueError("journal_pr_base_commit_mismatch")
    if not isinstance(head_ref, str) or not _BRANCH.fullmatch(head_ref):
        raise ValueError("journal_pr_head_branch_invalid")
    if changed_paths != [_PATH]:
        raise ValueError("journal_pr_changed_paths_invalid")

    base_report = validate_serial_journal(base_journal)
    proposed_report = validate_serial_journal(proposed_journal)
    base_events = base_journal["events"]
    proposed_events = proposed_journal["events"]
    if proposed_journal.get("initial_state_commit") != base_journal.get("initial_state_commit"):
        raise ValueError("journal_pr_genesis_changed")
    if len(proposed_events) != len(base_events) + 1:
        raise ValueError("journal_pr_must_append_exactly_one_event")
    if proposed_events[:-1] != base_events:
        raise ValueError("journal_pr_history_rewritten")
    appended = proposed_events[-1]
    if appended.get("sequence") != len(base_events):
        raise ValueError("journal_pr_appended_sequence_invalid")
    if appended.get("previous_hash") != base_report["last_event_hash"]:
        raise ValueError("journal_pr_appended_parent_invalid")
    return {
        "schema": "astra.caption.serial_journal_pr_validation.v1",
        "base_sha": actual_base_sha,
        "base_digest": canonical_journal_digest(base_journal),
        "proposed_digest": canonical_journal_digest(proposed_journal),
        "event_count_before": base_report["event_count"],
        "event_count_after": proposed_report["event_count"],
        "appended_event": appended,
        "completed_lanes": proposed_report["completed_lanes"],
        "publication_authorized": False,
        "upload_called": False,
    }
