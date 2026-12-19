"""Fail-closed gate for one-at-a-time nine-lane publication orchestration.

This validates protocol ordering only. It does not verify signatures, perform
uploads, write state, or grant publication authorization.
"""
from __future__ import annotations

import re
from typing import Any

from astra_v2.caption_lane_batch_state import LANES

_COMMIT = re.compile(r"[0-9a-f]{40}")


def validate_next_serial_item(
    *,
    completed: list[dict[str, Any]],
    next_item: dict[str, Any],
    current_state_commit: str,
    initial_state_commit: str,
) -> dict[str, Any]:
    if not isinstance(current_state_commit, str) or not _COMMIT.fullmatch(current_state_commit):
        raise ValueError("serial_current_state_commit_invalid")
    if not isinstance(initial_state_commit, str) or not _COMMIT.fullmatch(initial_state_commit):
        raise ValueError("serial_initial_state_commit_invalid")
    if not isinstance(completed, list) or len(completed) >= len(LANES):
        raise ValueError("serial_completed_prefix_invalid")
    if not isinstance(next_item, dict):
        raise ValueError("serial_next_item_invalid")

    candidate_ids: set[str] = set()
    video_ids: set[str] = set()
    previous_commit = None
    for index, record in enumerate(completed):
        if not isinstance(record, dict) or record.get("lane") != LANES[index]:
            raise ValueError("serial_completed_lane_order_invalid")
        if record.get("upload_status") != "public_upload_confirmed":
            raise ValueError("serial_previous_upload_not_confirmed")
        if record.get("privacy_status") != "public" or record.get("processing_status") != "processed":
            raise ValueError("serial_previous_upload_readback_incomplete")
        if record.get("state_reconciled") is not True:
            raise ValueError("serial_previous_state_not_reconciled")
        before = record.get("state_commit_before")
        after = record.get("state_commit_after")
        if not isinstance(before, str) or not _COMMIT.fullmatch(before):
            raise ValueError("serial_previous_state_commit_before_invalid")
        if not isinstance(after, str) or not _COMMIT.fullmatch(after):
            raise ValueError("serial_previous_state_commit_after_invalid")
        expected_before = previous_commit if previous_commit is not None else initial_state_commit
        if before != expected_before:
            raise ValueError("serial_state_commit_chain_broken")
        if after == before:
            raise ValueError("serial_reconciliation_did_not_advance_state")
        previous_commit = after

        candidate_id = record.get("candidate_id")
        video_id = record.get("video_id")
        if not isinstance(candidate_id, str) or not candidate_id.strip() or candidate_id in candidate_ids:
            raise ValueError("serial_candidate_identity_duplicate_or_missing")
        if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id) or video_id in video_ids:
            raise ValueError("serial_video_identity_duplicate_or_invalid")
        candidate_ids.add(candidate_id)
        video_ids.add(video_id)

    expected_current = previous_commit if previous_commit is not None else initial_state_commit
    if expected_current != current_state_commit:
        raise ValueError("serial_current_state_does_not_match_last_reconciliation")

    index = len(completed)
    lane = LANES[index]
    if next_item.get("lane") != lane:
        raise ValueError("serial_next_lane_order_invalid")
    candidate_id = next_item.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id.strip() or candidate_id in candidate_ids:
        raise ValueError("serial_next_candidate_duplicate_or_missing")
    preflight = next_item.get("fresh_preflight")
    if not isinstance(preflight, dict) or preflight.get("schema") != "astra.caption.lane_fresh_preflight.v1":
        raise ValueError("serial_next_fresh_preflight_missing")
    if preflight.get("candidate_id") != candidate_id:
        raise ValueError("serial_next_preflight_candidate_mismatch")
    snapshot = preflight.get("snapshot")
    if not isinstance(snapshot, dict) or snapshot.get("source_branch") != "astra-state":
        raise ValueError("serial_next_preflight_state_branch_invalid")
    if snapshot.get("source_commit") != current_state_commit:
        raise ValueError("serial_next_preflight_stale_after_reconciliation")

    return {
        "schema": "astra.caption.nine_lane_serial_gate.v1",
        "decision": "next_item_protocol_valid",
        "lane": lane,
        "index": index,
        "candidate_id": candidate_id,
        "state_commit": current_state_commit,
        "publication_authorized": False,
        "upload_called": False,
    }
