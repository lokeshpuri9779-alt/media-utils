"""Idempotently reconcile one confirmed caption-lane public upload to ASTRA state.

This runs only after YouTube readback confirms privacyStatus=public. It updates
the existing v2 state and protected duplicate ledger; it never uploads media.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import json
import os
import re
from pathlib import Path

from astra_v2.control import IST, state_for_day
from astra_v2.caption_lane_attempt_ledger import _atomic_write as _write_attempt_ledger, _load_ledger


def _load(path: Path, label: str) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError(label + "_missing_or_invalid")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(label + "_invalid") from exc
    if not isinstance(value, dict):
        raise ValueError(label + "_invalid")
    return value


def _atomic_write(path: Path, value: dict) -> None:
    if path.is_symlink():
        raise ValueError("state_reconcile_target_must_not_be_symlink")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".caption-lane.tmp")
    if temporary.exists() or temporary.is_symlink():
        raise ValueError("state_reconcile_temporary_file_already_exists")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        # Persist the directory entry as well as the file contents. Without
        # this, a sudden host crash can lose the rename after fsync(file).
        directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        directory_descriptor = os.open(path.parent, directory_flags)
        try:
            os.fsync(directory_descriptor)
        finally:
            os.close(directory_descriptor)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def reconcile_confirmed_caption_upload(
    *, state_path, duplicate_protection_path, upload_result_path, upload_attempt_path, attempt_ledger_path=None, now=None, already_reconciled_only=False,
):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("state_reconcile_now_must_be_timezone_aware")
    now = now.astimezone(timezone.utc)

    result = _load(Path(upload_result_path), "caption_upload_result")
    attempt = _load(Path(upload_attempt_path), "caption_upload_attempt")
    if (attempt.get("schema") != "astra.caption.lane_upload_attempt.v1"
            or attempt.get("status") != "attempt_consumed_before_upload_call"
            or attempt.get("automatic_retry") is not False):
        raise ValueError("caption_upload_attempt_not_consumed_or_retryable")
    for field in ("attempt_id", "candidate_id", "channel_id"):
        if not isinstance(attempt.get(field), str) or not attempt.get(field).strip():
            raise ValueError("caption_upload_attempt_identity_incomplete")
        if attempt.get(field) != result.get(field):
            raise ValueError("caption_upload_attempt_result_mismatch:" + field)
    if not isinstance(attempt.get("video_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", attempt["video_sha256"]):
        raise ValueError("caption_upload_attempt_video_digest_invalid")
    if (result.get("schema") != "astra.caption.lane_upload_result.v1"
            or result.get("status") != "public_upload_confirmed"
            or result.get("published") is not True
            or result.get("privacy_status") != "public"
            or result.get("upload_status") != "processed"
            or result.get("automatic_retry") is not False):
        raise ValueError("caption_upload_not_confirmed_public")
    attempt_ledger_file = Path(attempt_ledger_path) if attempt_ledger_path else None
    attempt_ledger = _load_ledger(attempt_ledger_file) if attempt_ledger_file else None
    attempt_ledger_row = None
    if attempt_ledger is not None:
        attempt_ledger_row = attempt_ledger["attempts"].get(result.get("attempt_id"))
        if not isinstance(attempt_ledger_row, dict):
            raise ValueError("caption_upload_attempt_missing_from_durable_ledger")
        if (attempt_ledger_row.get("candidate_id") != result.get("candidate_id")
                or attempt_ledger_row.get("channel_id") != result.get("channel_id")
                or attempt_ledger_row.get("video_sha256") != attempt.get("video_sha256")
                or attempt_ledger_row.get("automatic_retry") is not False):
            raise ValueError("caption_upload_attempt_durable_ledger_mismatch")
        if attempt_ledger_row.get("status") not in {"reserved_before_upload", "public_upload_confirmed"}:
            raise ValueError("caption_upload_attempt_durable_ledger_status_invalid")
        if (attempt_ledger_row.get("status") == "public_upload_confirmed"
                and (attempt_ledger_row.get("video_id") != result.get("video_id")
                     or attempt_ledger_row.get("url") != result.get("url")
                     or attempt_ledger_row.get("uploaded_at") != result.get("uploaded_at"))):
            raise ValueError("caption_upload_attempt_durable_confirmation_mismatch")
    candidate_id = result.get("candidate_id")
    video_id = result.get("video_id")
    channel_id = result.get("channel_id")
    url = result.get("url")
    if not all(isinstance(x, str) and x.strip() for x in (
        candidate_id, video_id, channel_id, url, result.get("attempt_id")
    )):
        raise ValueError("caption_upload_identity_incomplete")
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError("caption_upload_video_id_invalid")
    if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", channel_id):
        raise ValueError("caption_upload_channel_id_invalid")
    if url != "https://www.youtube.com/watch?v=" + video_id:
        raise ValueError("caption_upload_url_mismatch")

    state_file = Path(state_path)
    duplicate_file = Path(duplicate_protection_path)
    state_raw = _load(state_file, "astra_v2_state")
    duplicate_raw = _load(duplicate_file, "duplicate_protection")
    if state_raw.get("version") != 2 or not isinstance(state_raw.get("published"), dict) or not isinstance(state_raw.get("pending"), dict):
        raise ValueError("astra_v2_state_schema_invalid")
    for field in ("attempts", "confirmed_today"):
        value = state_raw.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("astra_v2_state_counter_invalid:" + field)
    if state_raw["confirmed_today"] > state_raw["attempts"]:
        raise ValueError("astra_v2_state_confirmed_exceeds_attempts")
    day = state_raw.get("day")
    try:
        if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
            raise ValueError
    except ValueError:
        raise ValueError("astra_v2_state_day_invalid") from None
    if duplicate_raw.get("schema_version") != 1 or not isinstance(duplicate_raw.get("published"), dict) or not isinstance(duplicate_raw.get("stories"), list):
        raise ValueError("duplicate_protection_schema_invalid")

    # Fail closed on malformed durable ledger rows. Silently skipping an
    # empty/non-object row could allow a duplicate video to be reconciled.
    for ledger_name, ledger in (("state", state_raw["published"]), ("duplicate", duplicate_raw["published"])):
        for existing_candidate, item in ledger.items():
            if (not isinstance(existing_candidate, str) or not existing_candidate.strip()
                    or not isinstance(item, dict)
                    or not isinstance(item.get("video_id"), str)
                    or not item.get("video_id").strip()):
                raise ValueError("caption_upload_" + ledger_name + "_ledger_entry_invalid")

    state_existing = state_raw["published"].get(candidate_id)
    duplicate_existing = duplicate_raw["published"].get(candidate_id)

    title = str(result.get("title") or "").strip()
    if not title:
        raise ValueError("caption_upload_title_missing")
    uploaded_at = result.get("uploaded_at")
    if not isinstance(uploaded_at, str) or not uploaded_at.strip():
        raise ValueError("caption_upload_timestamp_missing")
    # Require an RFC 3339 timestamp with an explicit UTC designator or
    # numeric offset. datetime.fromisoformat alone accepts date-only values,
    # naive local times, and several non-RFC3339 forms.
    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})",
        uploaded_at,
    ):
        raise ValueError("caption_upload_timestamp_invalid")
    try:
        parsed_upload = datetime.fromisoformat(uploaded_at.replace("Z", "+00:00"))
        if parsed_upload.tzinfo is None or parsed_upload.utcoffset() is None:
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        raise ValueError("caption_upload_timestamp_invalid") from None
    if parsed_upload.astimezone(timezone.utc) > now + timedelta(minutes=5):
        raise ValueError("caption_upload_timestamp_in_future")

    def history_matches(existing):
        return (
            isinstance(existing, dict)
            and existing.get("video_id") == video_id
            and existing.get("channel_id") == channel_id
            and existing.get("content_lane") == "caption_only_nonfiction"
            and existing.get("title") == title
            and existing.get("format") == "short"
            and existing.get("uploaded_at") == uploaded_at
        )

    if state_existing and not history_matches(state_existing):
        raise ValueError("caption_upload_candidate_already_has_conflicting_history")
    if duplicate_existing and not history_matches(duplicate_existing):
        raise ValueError("caption_upload_candidate_already_has_conflicting_history")
    # A video ID must belong to exactly one candidate across both durable
    # ledgers, including the already-reconciled fast path.
    for ledger_name, ledger in (("state", state_raw["published"]), ("duplicate", duplicate_raw["published"])):
        for existing_candidate, item in ledger.items():
            if (existing_candidate != candidate_id and isinstance(item, dict)
                    and item.get("video_id") == video_id):
                raise ValueError("caption_upload_video_id_already_in_" + ledger_name + "_ledger")

    if state_existing and duplicate_existing:
        if attempt_ledger_row is not None and attempt_ledger_row.get("status") == "reserved_before_upload":
            attempt_ledger_row.update({
                "status": "public_upload_confirmed",
                "video_id": video_id,
                "url": url,
                "uploaded_at": uploaded_at,
                "confirmed_at": now.isoformat(),
            })
            _write_attempt_ledger(attempt_ledger_file, attempt_ledger)
        return {
            "status": "already_reconciled",
            "candidate_id": candidate_id,
            "video_id": video_id,
            "state_written": False,
        }
    if already_reconciled_only:
        raise ValueError("caption_upload_not_already_reconciled_in_both_ledgers")

    confirmed_at = now.isoformat()
    state = state_for_day(state_raw, now=now)
    duplicate = duplicate_raw
    entry = {
        "video_id": video_id, "confirmed_at": confirmed_at,
        "title": title, "format": "short", "uploaded_at": uploaded_at,
        "channel_id": channel_id, "content_lane": "caption_only_nonfiction",
    }
    if not state_existing:
        uploaded_local_day = parsed_upload.astimezone(IST).date()
        reconciliation_local_day = now.astimezone(IST).date()
        same_day_upload = uploaded_local_day == reconciliation_local_day
        if same_day_upload:
            state["attempts"] = int(state.get("attempts", 0)) + 1
            state["confirmed_today"] = int(state.get("confirmed_today", 0)) + 1
            state["last_attempt_at"] = parsed_upload.astimezone(timezone.utc).isoformat()
            state["last_outcome"] = "caption_lane_publication_confirmed"
        else:
            # A delayed recovery must not consume today's quota or create a false cooldown.
            state["last_outcome"] = "caption_lane_historical_publication_reconciled"
        state["last_error"] = ""
        state["published"][candidate_id] = entry
        state["last_workflow_result"] = {
            "at": confirmed_at,
            "outcome": "caption_lane_publication_confirmed" if same_day_upload else "caption_lane_historical_publication_reconciled",
            "candidate_id": candidate_id, "video_id": video_id,
            "fresh_upload_attempted": same_day_upload,
            "fresh_publication_confirmed": same_day_upload,
            "historical_publication_confirmed": not same_day_upload,
            "channel_id": channel_id, "attempt_id": result["attempt_id"],
        }
    if not duplicate_existing:
        duplicate["published"][candidate_id] = entry

    # Each ledger is updated only if missing. A rerun can repair a partial
    # two-file commit without incrementing the daily count twice.
    if not duplicate_existing:
        _atomic_write(duplicate_file, duplicate)
    if not state_existing:
        _atomic_write(state_file, state)
    if attempt_ledger_row is not None and attempt_ledger_row.get("status") == "reserved_before_upload":
        attempt_ledger_row.update({
            "status": "public_upload_confirmed",
            "video_id": video_id,
            "url": url,
            "uploaded_at": uploaded_at,
            "confirmed_at": now.isoformat(),
        })
        _write_attempt_ledger(attempt_ledger_file, attempt_ledger)
    return {
        "status": "caption_lane_publication_reconciled",
        "candidate_id": candidate_id, "video_id": video_id,
        "state_written": True, "duplicate_ledger_written": True,
        "confirmed_today": state["confirmed_today"],
        "local_day_ist": now.astimezone(IST).date().isoformat(),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True)
    parser.add_argument("--duplicate-protection", required=True)
    parser.add_argument("--upload-result", required=True)
    parser.add_argument("--upload-attempt", required=True)
    parser.add_argument("--attempt-ledger")
    parser.add_argument("--already-reconciled-only", action="store_true")
    args = parser.parse_args(argv)
    result = reconcile_confirmed_caption_upload(
        state_path=args.state,
        duplicate_protection_path=args.duplicate_protection,
        upload_result_path=args.upload_result,
        upload_attempt_path=args.upload_attempt,
        attempt_ledger_path=args.attempt_ledger,
        already_reconciled_only=args.already_reconciled_only,
    )
    print("ASTRA_CAPTION_LANE_STATE_RECONCILE=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
