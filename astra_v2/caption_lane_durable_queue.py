"""Durable, non-publishing admission ledger for caption-only candidates.

The caller must first run verify_caption_lane_release_authorization and pass its
result here. This module records queue admission only; it never consumes an
upload attempt, grants publisher eligibility, or uploads media. The workflow
must run under the shared astra-v2-publishing concurrency group, re-fetch the
state branch immediately before admission, and commit with a non-forced push.
"""
from __future__ import annotations
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = "astra.caption.lane_durable_queue.v1"
STATUSES = {"pending_release_review", "cancelled", "expired"}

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

def _digest(path: Path, label: str) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError(label + "_missing_or_invalid")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def _atomic_write(path: Path, value: dict) -> None:
    if path.is_symlink():
        raise ValueError("caption_queue_target_must_not_be_symlink")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".caption-queue.tmp")
    if temporary.exists() or temporary.is_symlink():
        raise ValueError("caption_queue_temporary_file_already_exists")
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

def _load_queue(path: Path) -> dict:
    if not path.exists() and not path.is_symlink():
        return {"schema": SCHEMA, "entries": {}}
    queue = _load(path, "caption_queue")
    if queue.get("schema") != SCHEMA or not isinstance(queue.get("entries"), dict):
        raise ValueError("caption_queue_schema_invalid")
    seen = set()
    for key, row in queue["entries"].items():
        if (not isinstance(key, str) or not key.strip() or not isinstance(row, dict)
                or row.get("candidate_id") != key or row.get("status") not in STATUSES
                or row.get("publisher_eligible") is not False or row.get("published") is not False):
            raise ValueError("caption_queue_entry_invalid")
        digest = row.get("video_sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError("caption_queue_video_digest_invalid")
        if row.get("status") == "pending_release_review":
            if digest in seen:
                raise ValueError("caption_queue_duplicate_video_digest")
            seen.add(digest)
    return queue

def admit_caption_candidate(*, bundle_dir, queue_path, verified_release_authorization,
                            release_authorization_path, current_state_commit,
                            fresh_preflight_path, state_path, duplicate_protection_path, now=None):
    """Append one candidate after the caller verifies its signed authorization."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("caption_queue_now_must_be_timezone_aware")
    now = now.astimezone(timezone.utc)
    auth = verified_release_authorization
    if (not isinstance(auth, dict)
            or auth.get("status") != "caption_lane_queue_integration_authorization_verified"
            or auth.get("queue_integration_authorized") is not True
            or auth.get("publisher_eligible") is not False
            or auth.get("queue_written") is not False or auth.get("published") is not False):
        raise ValueError("caption_queue_signed_integration_authorization_required")
    try:
        expiry = datetime.fromisoformat(auth["expires_at"].replace("Z", "+00:00"))
        if expiry.tzinfo is None or expiry.utcoffset() is None:
            raise ValueError
    except (KeyError, AttributeError, TypeError, ValueError, OverflowError):
        raise ValueError("caption_queue_authorization_expiry_invalid") from None
    if expiry.astimezone(timezone.utc) <= now:
        raise ValueError("caption_queue_authorization_expired")

    root = Path(bundle_dir).resolve()
    preview_path = root / "caption-lane-queue-write-preview.json"
    preview = _load(preview_path, "caption_queue_write_preview")
    if preview.get("schema") != "astra.caption.lane_queue_write_preview.v1":
        raise ValueError("caption_queue_write_preview_schema_invalid")
    candidate_id = preview.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id.strip() or auth.get("candidate_id") != candidate_id:
        raise ValueError("caption_queue_candidate_identity_invalid")
    if any(preview.get(flag) is not False for flag in (
        "production_approved", "production_ready", "publisher_eligible", "queue_written", "published")):
        raise ValueError("caption_queue_preview_must_remain_non_publishable")
    if preview.get("requires_separate_live_queue_activation") is not True:
        raise ValueError("caption_queue_preview_activation_contract_missing")
    evidence, record = preview.get("evidence"), preview.get("queue_record")
    if not isinstance(evidence, dict) or not isinstance(record, dict) or record.get("content_id") != candidate_id:
        raise ValueError("caption_queue_preview_evidence_missing")
    if (record.get("genre") != "nonfiction" or record.get("format") != "short"
            or record.get("renderer") != "caption_only"):
        raise ValueError("caption_queue_record_type_invalid")

    candidate_hash = _digest(root / "candidate.json", "caption_queue_candidate")
    video_hash = _digest(root / "rayvan-short.mp4", "caption_queue_video")
    captions_hash = _digest(root / "rayvan-short.captions.json", "caption_queue_captions")
    if (evidence.get("candidate_sha256") != candidate_hash or evidence.get("video_sha256") != video_hash
            or evidence.get("captions_sha256") != captions_hash):
        raise ValueError("caption_queue_media_evidence_digest_mismatch")
    authorization_hash = _digest(Path(release_authorization_path), "caption_queue_release_authorization")
    preflight_path = Path(fresh_preflight_path)
    preflight = _load(preflight_path, "caption_queue_fresh_preflight")
    snapshot = preflight.get("snapshot")
    admission = preflight.get("admission")
    if preflight.get("schema") != "astra.caption.lane_fresh_preflight.v1":
        raise ValueError("caption_queue_fresh_preflight_schema_invalid")
    if preflight.get("candidate_id") != candidate_id or preflight.get("authorization_verified") is not True:
        raise ValueError("caption_queue_fresh_preflight_candidate_or_authorization_invalid")
    if any(preflight.get(flag) is not False for flag in (
        "publisher_eligibility_granted", "queue_written", "published")):
        raise ValueError("caption_queue_fresh_preflight_must_remain_non_publishable")
    if (not isinstance(admission, dict)
            or admission.get("schema") != "astra.caption.admission_preflight.v1"
            or admission.get("content_id") != candidate_id
            or admission.get("admission_preflight") != "pass"
            or admission.get("duplicate_history_checked") is not True
            or admission.get("quota_and_spacing_preflight_checked") is not True
            or admission.get("live_quota_checked") is not False
            or admission.get("final_duplicate_check_required") is not True
            or admission.get("fresh_live_preflight_required") is not True
            or any(admission.get(flag) is not False for flag in (
                "production_approved", "production_ready", "publisher_eligible",
                "queue_written", "published"))):
        raise ValueError("caption_queue_fresh_admission_preflight_not_clear")
    if (preflight.get("fresh_duplicate_history_checked") is not True
            or preflight.get("fresh_internal_daily_quota_and_spacing_checked") is not True
            or preflight.get("external_platform_quota_checked") is not False
            or preflight.get("external_platform_duplicate_check_required") is not True):
        raise ValueError("caption_queue_fresh_preflight_checks_incomplete")
    if not isinstance(current_state_commit, str) or len(current_state_commit) != 40:
        raise ValueError("caption_queue_state_commit_invalid")
    if (not isinstance(snapshot, dict)
            or snapshot.get("source_branch") != "astra-state"
            or snapshot.get("source_commit") != current_state_commit):
        raise ValueError("caption_queue_state_snapshot_stale")
    try:
        fetched_at = datetime.fromisoformat(snapshot["fetched_at"].replace("Z", "+00:00"))
        if fetched_at.tzinfo is None or fetched_at.utcoffset() is None:
            raise ValueError
        fetched_at = fetched_at.astimezone(timezone.utc)
        age_seconds = snapshot["age_seconds"]
        if type(age_seconds) is not int or not 0 <= age_seconds <= 300:
            raise ValueError
        if fetched_at > now + timedelta(minutes=1) or now - fetched_at > timedelta(minutes=5):
            raise ValueError
    except (KeyError, AttributeError, TypeError, ValueError, OverflowError):
        raise ValueError("caption_queue_state_snapshot_freshness_invalid") from None

    state = _load(Path(state_path), "caption_queue_state")
    state_hash = _digest(Path(state_path), "caption_queue_state")
    if snapshot.get("sha256") != state_hash:
        raise ValueError("caption_queue_state_snapshot_digest_mismatch")
    duplicate = _load(Path(duplicate_protection_path), "caption_queue_duplicate_protection")
    if (state.get("version") != 2 or not isinstance(state.get("published"), dict)
            or duplicate.get("schema_version") != 1 or not isinstance(duplicate.get("published"), dict)):
        raise ValueError("caption_queue_publication_history_invalid")
    for history in (state["published"], duplicate["published"]):
        if candidate_id in history:
            raise ValueError("caption_queue_candidate_already_published")
        if any(isinstance(row, dict) and row.get("video_id") == record.get("video_id")
               for row in history.values()):
            raise ValueError("caption_queue_video_already_published")

    queue_file = Path(queue_path)
    queue = _load_queue(queue_file)
    preview_hash = _digest(preview_path, "caption_queue_preview")
    existing = queue["entries"].get(candidate_id)
    if existing:
        if (existing.get("queue_preview_sha256") == preview_hash
                and existing.get("release_authorization_sha256") == authorization_hash
                and existing.get("status") == "pending_release_review"):
            return {"status": "already_admitted", "candidate_id": candidate_id,
                    "queue_written": True, "publisher_eligible": False, "published": False}
        raise ValueError("caption_queue_candidate_already_reserved")
    if any(row.get("video_sha256") == video_hash and row.get("status") == "pending_release_review"
           for row in queue["entries"].values()):
        raise ValueError("caption_queue_duplicate_video_already_reserved")

    queue["entries"][candidate_id] = {
        "candidate_id": candidate_id, "channel_id": preview.get("channel_id"),
        "status": "pending_release_review", "queue_record": record,
        "candidate_sha256": candidate_hash, "video_sha256": video_hash,
        "captions_sha256": captions_hash, "queue_preview_sha256": preview_hash,
        "release_authorization_sha256": authorization_hash,\n        "fresh_preflight_sha256": _digest(preflight_path, "caption_queue_fresh_preflight"),
        "authorized_by": auth.get("authorized_by"),
        "authorization_expires_at": expiry.astimezone(timezone.utc).isoformat(),
        "admitted_at": now.isoformat(), "source_state_commit": current_state_commit,
        "publisher_eligible": False, "published": False, "upload_attempt_consumed": False,
    }
    _atomic_write(queue_file, queue)
    return {"status": "caption_candidate_admitted_pending_release_review",
            "candidate_id": candidate_id, "queue_written": True,
            "publisher_eligible": False, "published": False, "upload_attempt_consumed": False}
