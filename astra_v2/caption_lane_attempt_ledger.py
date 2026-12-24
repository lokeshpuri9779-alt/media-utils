"""Durable one-attempt ledger for caption-only YouTube publication.

A local marker inside a downloaded artifact is not sufficient: a workflow rerun
downloads the original immutable artifact again. This ledger is committed to
the protected ASTRA state branch before the YouTube upload call.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import uuid

SCHEMA = "astra.caption.lane_upload_attempt_ledger.v1"


def _read_json(path: Path, label: str) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError(label + "_missing_or_invalid")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(label + "_invalid") from exc
    if not isinstance(value, dict):
        raise ValueError(label + "_invalid")
    return value


def _sha256(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError("attempt_video_missing_or_invalid")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write(path: Path, value: dict) -> None:
    if path.is_symlink():
        raise ValueError("attempt_ledger_target_must_not_be_symlink")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".reserve.tmp")
    if temporary.exists() or temporary.is_symlink():
        raise ValueError("attempt_ledger_temporary_file_already_exists")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _load_ledger(path: Path) -> dict:
    if not path.exists() and not path.is_symlink():
        return {"schema": SCHEMA, "attempts": {}}
    ledger = _read_json(path, "attempt_ledger")
    if ledger.get("schema") != SCHEMA or not isinstance(ledger.get("attempts"), dict):
        raise ValueError("attempt_ledger_schema_invalid")
    seen_candidates = set()
    for key, row in ledger["attempts"].items():
        if (not isinstance(key, str) or not isinstance(row, dict)
                or row.get("attempt_id") != key
                or not isinstance(row.get("candidate_id"), str) or not row["candidate_id"].strip()
                or not isinstance(row.get("channel_id"), str) or not row["channel_id"].strip()
                or not re.fullmatch(r"[0-9a-f]{64}", str(row.get("video_sha256") or ""))
                or row.get("automatic_retry") is not False
                or row.get("status") not in {"reserved_before_upload", "public_upload_confirmed"}):
            raise ValueError("attempt_ledger_entry_invalid")
        candidate_id = row["candidate_id"]
        if candidate_id in seen_candidates:
            raise ValueError("attempt_ledger_duplicate_candidate")
        seen_candidates.add(candidate_id)
    return ledger


def reserve_upload_attempt(
    *, ledger_path, authorization_path, candidate_path, video_path,
    expected_channel_id, now=None,
) -> dict:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("attempt_ledger_now_must_be_timezone_aware")
    now = now.astimezone(timezone.utc)

    authorization = _read_json(Path(authorization_path), "publish_authorization")
    candidate = _read_json(Path(candidate_path), "candidate")
    attempt_id = authorization.get("attempt_id")
    candidate_id = candidate.get("content_id")
    channel_id = authorization.get("channel_id")
    if not isinstance(attempt_id, str):
        raise ValueError("attempt_ledger_attempt_id_invalid")
    try:
        uuid.UUID(attempt_id)
    except (ValueError, AttributeError, TypeError):
        raise ValueError("attempt_ledger_attempt_id_invalid") from None
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        raise ValueError("attempt_ledger_candidate_id_invalid")
    if channel_id != expected_channel_id or not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", str(channel_id or "")):
        raise ValueError("attempt_ledger_channel_mismatch")
    if authorization.get("candidate_id") != candidate_id:
        raise ValueError("attempt_ledger_authorization_candidate_mismatch")
    if authorization.get("one_public_upload_authorized") is not True:
        raise ValueError("attempt_ledger_public_upload_not_authorized")
    if authorization.get("automatic_retry_authorized") is not False:
        raise ValueError("attempt_ledger_automatic_retry_must_be_false")
    if type(authorization.get("made_for_kids")) is not bool:
        raise ValueError("attempt_ledger_made_for_kids_invalid")
    if any(candidate.get(flag) is not False for flag in ("approved", "production_ready", "published")):
        raise ValueError("attempt_ledger_candidate_safety_flags_invalid")

    expires_at = authorization.get("expires_at")
    if not isinstance(expires_at, str) or not expires_at.strip():
        raise ValueError("attempt_ledger_authorization_expiry_missing")
    try:
        expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        if expiry.tzinfo is None or expiry.utcoffset() is None:
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        raise ValueError("attempt_ledger_authorization_expiry_invalid") from None
    if expiry.astimezone(timezone.utc) <= now:
        raise ValueError("attempt_ledger_authorization_expired")

    video_digest = _sha256(Path(video_path))
    ledger_file = Path(ledger_path)
    ledger = _load_ledger(ledger_file)
    if attempt_id in ledger["attempts"]:
        raise ValueError("caption_lane_upload_attempt_already_consumed")
    if any(row.get("candidate_id") == candidate_id for row in ledger["attempts"].values()):
        raise ValueError("caption_lane_candidate_attempt_already_consumed")

    record = {
        "attempt_id": attempt_id,
        "candidate_id": candidate_id,
        "channel_id": channel_id,
        "video_sha256": video_digest,
        "consumed_at": now.isoformat(),
        "status": "reserved_before_upload",
        "automatic_retry": False,
    }
    ledger["attempts"][attempt_id] = record
    _atomic_write(ledger_file, ledger)
    return {"status": "caption_lane_upload_attempt_reserved", **record}


def verify_reserved_attempt(*, ledger_path, authorization, candidate, video_path, expected_channel_id):
    ledger = _load_ledger(Path(ledger_path))
    attempt_id = authorization.get("attempt_id")
    candidate_id = candidate.get("content_id")
    row = ledger["attempts"].get(attempt_id)
    if not isinstance(row, dict) or row.get("status") != "reserved_before_upload":
        raise ValueError("caption_lane_durable_attempt_not_reserved")
    if (row.get("candidate_id") != candidate_id
            or row.get("channel_id") != expected_channel_id
            or row.get("video_sha256") != _sha256(Path(video_path))
            or authorization.get("candidate_id") != candidate_id
            or authorization.get("channel_id") != expected_channel_id):
        raise ValueError("caption_lane_durable_attempt_identity_mismatch")
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--authorization", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--video", required=True)
    parser.add_argument("--expected-channel-id", required=True)
    args = parser.parse_args(argv)
    result = reserve_upload_attempt(
        ledger_path=args.ledger,
        authorization_path=args.authorization,
        candidate_path=args.candidate,
        video_path=args.video,
        expected_channel_id=args.expected_channel_id,
    )
    print("ASTRA_CAPTION_ATTEMPT_LEDGER=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
