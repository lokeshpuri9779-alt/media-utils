"""Verify a completed durable reconciliation before journaling its commit.

Pure validation only: no filesystem access, Git operations, uploads or writes.
The caller must obtain state/ledger snapshots and commit IDs from trusted
readbacks after the existing reconciliation command has completed.
"""
from __future__ import annotations
import re
from typing import Any

_COMMIT = re.compile(r"[0-9a-f]{40}")
_VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
_CHANNEL = re.compile(r"UC[A-Za-z0-9_-]{22}")

def _require_text(value: Any, code: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(code)
    return value

def build_reconciliation_event(
    *, reconciliation_result: dict[str, Any], upload_result: dict[str, Any],
    upload_attempt: dict[str, Any], state_snapshot: dict[str, Any],
    duplicate_snapshot: dict[str, Any], state_commit_before: str,
    state_commit_after: str,
) -> dict[str, Any]:
    """Return journal event fields only when both durable ledgers prove the upload."""
    if not isinstance(reconciliation_result, dict) or reconciliation_result.get("status") != "caption_lane_publication_reconciled":
        raise ValueError("serial_reconciliation_result_status_invalid")
    if reconciliation_result.get("state_written") is not True or reconciliation_result.get("duplicate_ledger_written") is not True:
        raise ValueError("serial_reconciliation_result_incomplete")
    if not isinstance(upload_result, dict) or upload_result.get("schema") != "astra.caption.lane_upload_result.v1":
        raise ValueError("serial_reconciliation_upload_result_invalid")
    if (upload_result.get("status") != "public_upload_confirmed"
            or upload_result.get("published") is not True
            or upload_result.get("privacy_status") != "public"
            or upload_result.get("upload_status") != "processed"
            or upload_result.get("automatic_retry") is not False):
        raise ValueError("serial_reconciliation_upload_not_public_processed")
    if not isinstance(upload_attempt, dict) or upload_attempt.get("schema") != "astra.caption.lane_upload_attempt.v1":
        raise ValueError("serial_reconciliation_attempt_invalid")
    if (upload_attempt.get("status") != "attempt_consumed_before_upload_call"
            or upload_attempt.get("automatic_retry") is not False):
        raise ValueError("serial_reconciliation_attempt_not_consumed")
    for field in ("attempt_id", "candidate_id", "channel_id"):
        if _require_text(upload_attempt.get(field), "serial_reconciliation_identity_missing") != _require_text(
            upload_result.get(field), "serial_reconciliation_identity_missing"
        ):
            raise ValueError("serial_reconciliation_attempt_result_mismatch")
    candidate_id = upload_result["candidate_id"]
    video_id = _require_text(upload_result.get("video_id"), "serial_reconciliation_video_id_invalid")
    channel_id = _require_text(upload_result.get("channel_id"), "serial_reconciliation_channel_id_invalid")
    title = _require_text(upload_result.get("title"), "serial_reconciliation_title_missing")
    uploaded_at = _require_text(upload_result.get("uploaded_at"), "serial_reconciliation_timestamp_missing")
    if not _VIDEO.fullmatch(video_id) or not _CHANNEL.fullmatch(channel_id):
        raise ValueError("serial_reconciliation_platform_identity_invalid")
    if upload_result.get("url") != "https://www.youtube.com/watch?v=" + video_id:
        raise ValueError("serial_reconciliation_video_url_mismatch")
    if not isinstance(upload_attempt.get("video_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", upload_attempt["video_sha256"]):
        raise ValueError("serial_reconciliation_video_digest_invalid")
    if not isinstance(state_snapshot, dict) or state_snapshot.get("version") != 2 or not isinstance(state_snapshot.get("published"), dict):
        raise ValueError("serial_reconciliation_state_snapshot_invalid")
    if not isinstance(duplicate_snapshot, dict) or duplicate_snapshot.get("schema_version") != 1 or not isinstance(duplicate_snapshot.get("published"), dict):
        raise ValueError("serial_reconciliation_duplicate_snapshot_invalid")

    expected = {
        "video_id": video_id, "channel_id": channel_id,
        "content_lane": "caption_only_nonfiction", "title": title,
        "format": "short", "uploaded_at": uploaded_at,
    }
    for name, snapshot in (("state", state_snapshot), ("duplicate", duplicate_snapshot)):
        entry = snapshot["published"].get(candidate_id)
        if not isinstance(entry, dict) or any(entry.get(k) != v for k, v in expected.items()):
            raise ValueError("serial_reconciliation_" + name + "_ledger_mismatch")

    if not isinstance(state_commit_before, str) or not _COMMIT.fullmatch(state_commit_before):
        raise ValueError("serial_reconciliation_before_commit_invalid")
    if not isinstance(state_commit_after, str) or not _COMMIT.fullmatch(state_commit_after):
        raise ValueError("serial_reconciliation_after_commit_invalid")
    if state_commit_before == state_commit_after:
        raise ValueError("serial_reconciliation_commit_not_advanced")
    if reconciliation_result.get("candidate_id") != candidate_id or reconciliation_result.get("video_id") != video_id:
        raise ValueError("serial_reconciliation_result_identity_mismatch")

    return {
        "video_id": video_id,
        "privacy_status": "public",
        "processing_status": "processed",
        "state_commit_before": state_commit_before,
        "state_commit_after": state_commit_after,
        "reconciliation_status": reconciliation_result["status"],
        "attempt_id": upload_attempt["attempt_id"],
        "channel_id": channel_id,
        "title": title,
        "uploaded_at": uploaded_at,
        "ledger_confirmation": "state_and_duplicate_ledgers_match",
    }
