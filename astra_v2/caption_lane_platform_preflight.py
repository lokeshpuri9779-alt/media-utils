"""Verify signed, short-lived external platform preflight evidence.

This module validates evidence produced by a trusted read-only YouTube API
observer. It does not call YouTube, write queue/state, approve production,
dispatch a publisher, or upload media.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from astra_v2.caption_handoff_contract import _canonical

SCHEMA = "astra.caption.lane_platform_preflight.v1"
PREVIEW = "astra.caption.lane_queue_preview.v1"
FRESH = "astra.caption.lane_fresh_preflight.v1"
MAX_EVIDENCE_AGE = timedelta(seconds=60)
MAX_EVIDENCE_LIFETIME = timedelta(seconds=60)
MIN_SPACING_MINUTES = 5
MAX_DAILY_UPLOADS = 100


def _read_json(path, label, limit=2 * 1024 * 1024):
    p = Path(path)
    if p.is_symlink() or not p.is_file() or p.stat().st_size > limit:
        raise ValueError(label + "_missing_or_invalid")
    try:
        raw = p.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(label + "_invalid") from exc
    if not isinstance(value, dict):
        raise ValueError(label + "_invalid")
    return value, raw


def _instant(value, label):
    if not isinstance(value, str):
        raise ValueError(label + "_invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError) as exc:
        raise ValueError(label + "_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(label + "_timezone_required")
    return parsed.astimezone(timezone.utc)


def verify_caption_lane_platform_preflight(
    *, bundle_dir, receipt_path, trusted_public_key, expected_channel_id,
    now=None, historical=False,
):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("platform_preflight_now_must_be_timezone_aware")
    now = now.astimezone(timezone.utc)
    if not isinstance(expected_channel_id, str) or not re.fullmatch(
            r"UC[A-Za-z0-9_-]{22}", expected_channel_id):
        raise ValueError("expected_youtube_channel_id_invalid")

    root = Path(bundle_dir).resolve()
    preview, preview_raw = _read_json(root / "caption-lane-queue-preview.json", "caption_lane_preview")
    fresh, fresh_raw = _read_json(root / "caption-lane-fresh-preflight.json", "caption_lane_fresh_preflight")
    if preview.get("schema") != PREVIEW or fresh.get("schema") != FRESH:
        raise ValueError("caption_lane_preflight_schema_invalid")
    candidate_id = preview.get("candidate_id")
    if not isinstance(candidate_id, str) or candidate_id != fresh.get("candidate_id"):
        raise ValueError("caption_lane_preflight_candidate_mismatch")
    if preview.get("release_authorized") is not False or fresh.get("publisher_eligibility_granted") is not False:
        raise ValueError("caption_lane_preflight_must_remain_non_publishable")
    if any(preview.get(k) is not False for k in (
            "production_approved", "production_ready", "publisher_eligible", "queue_written", "published")):
        raise ValueError("caption_lane_preview_must_remain_non_publishable")
    if any(fresh.get(k) is not False for k in ("queue_written", "published")):
        raise ValueError("caption_lane_fresh_preflight_must_remain_read_only")
    if fresh.get("external_platform_quota_checked") is not False:
        raise ValueError("fresh_preflight_must_not_claim_external_platform_check")

    document, _ = _read_json(receipt_path, "platform_preflight_receipt")
    if set(document) != {"record", "signature_ed25519"}:
        raise ValueError("platform_preflight_receipt_schema_invalid")
    record = document["record"]
    required = {
        "schema", "decision", "observer_id", "channel_id", "candidate_id",
        "preview_sha256", "fresh_preflight_sha256", "candidate_sha256",
        "video_sha256", "captions_sha256", "checked_at", "expires_at",
        "history_complete", "matched_content_hashes", "matched_title_keys",
        "daily_limit", "uploads_today", "pending_uploads",
        "minimum_spacing_minutes", "last_public_upload_at",
        "daily_limit_source", "pending_uploads_scope",
    }
    optional = {"serial_jit_gate_sha256"}
    if (not isinstance(record, dict) or not required.issubset(record)
            or set(record) - required - optional):
        raise ValueError("platform_preflight_record_schema_invalid")
    serial_jit_digest = record.get("serial_jit_gate_sha256")
    if serial_jit_digest is not None and not re.fullmatch(r"[0-9a-f]{64}", str(serial_jit_digest)):
        raise ValueError("platform_preflight_serial_jit_digest_invalid")
    if record.get("schema") != SCHEMA or record.get("decision") != "platform_preflight_clear":
        raise ValueError("platform_preflight_decision_invalid")
    observer = record.get("observer_id")
    if not isinstance(observer, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{3,100}", observer):
        raise ValueError("platform_preflight_observer_identity_invalid")
    if record.get("channel_id") != expected_channel_id:
        raise ValueError("platform_preflight_channel_mismatch")
    if record.get("candidate_id") != candidate_id:
        raise ValueError("platform_preflight_candidate_binding_mismatch")
    if record.get("preview_sha256") != hashlib.sha256(preview_raw).hexdigest():
        raise ValueError("platform_preflight_preview_digest_mismatch")
    if record.get("fresh_preflight_sha256") != hashlib.sha256(fresh_raw).hexdigest():
        raise ValueError("platform_preflight_fresh_report_digest_mismatch")
    evidence = preview.get("evidence")
    if not isinstance(evidence, dict):
        raise ValueError("caption_lane_preview_evidence_missing")
    for field in ("candidate_sha256", "video_sha256", "captions_sha256"):
        digest = evidence.get(field)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("caption_lane_preview_digest_invalid:" + field)
        if record.get(field) != digest:
            raise ValueError("platform_preflight_media_digest_mismatch:" + field)

    checked = _instant(record.get("checked_at"), "platform_preflight_checked_at")
    expires = _instant(record.get("expires_at"), "platform_preflight_expires_at")
    if expires <= checked or expires - checked > MAX_EVIDENCE_LIFETIME:
        raise ValueError("platform_preflight_evidence_expired_or_overlong")
    if not historical:
        if checked > now + timedelta(seconds=5):
            raise ValueError("platform_preflight_checked_at_from_future")
        if now - checked > MAX_EVIDENCE_AGE:
            raise ValueError("platform_preflight_evidence_stale")
        if expires <= now:
            raise ValueError("platform_preflight_evidence_expired_or_overlong")

    if record.get("history_complete") is not True:
        raise ValueError("platform_preflight_history_incomplete")
    if record.get("daily_limit_source") != "operator_confirmed_youtube_studio":
        raise ValueError("platform_preflight_daily_limit_source_unverified")
    if record.get("pending_uploads_scope") != "youtube_api_visible_processing_resources_plus_operator_session_check":
        raise ValueError("platform_preflight_pending_upload_scope_unverified")
    for field in ("matched_content_hashes", "matched_title_keys"):
        values = record.get(field)
        if not isinstance(values, list) or values:
            raise ValueError("platform_preflight_duplicate_detected_or_unverifiable:" + field)
    daily = record.get("daily_limit")
    used = record.get("uploads_today")
    pending = record.get("pending_uploads")
    spacing = record.get("minimum_spacing_minutes")
    for value, label in ((daily, "daily_limit"), (used, "uploads_today"),
                         (pending, "pending_uploads"), (spacing, "minimum_spacing_minutes")):
        if type(value) is not int or value < 0:
            raise ValueError("platform_preflight_" + label + "_invalid")
    if not 1 <= daily <= MAX_DAILY_UPLOADS or used >= daily:
        raise ValueError("platform_preflight_daily_quota_blocked")
    if pending != 0:
        raise ValueError("platform_preflight_pending_upload_blocked")
    if spacing < MIN_SPACING_MINUTES:
        raise ValueError("platform_preflight_spacing_policy_too_weak")
    last = record.get("last_public_upload_at")
    if last is not None:
        last_at = _instant(last, "platform_preflight_last_public_upload_at")
        if not historical and (last_at > now or now - last_at < timedelta(minutes=MIN_SPACING_MINUTES)):
            raise ValueError("platform_preflight_minimum_spacing_blocked")

    try:
        raw_key = base64.b64decode(trusted_public_key, validate=True)
        signature = base64.b64decode(document["signature_ed25519"], validate=True)
        if len(raw_key) != 32 or len(signature) != 64:
            raise ValueError("platform_preflight_signature_length_invalid")
        Ed25519PublicKey.from_public_bytes(raw_key).verify(signature, _canonical(record))
    except (ValueError, TypeError, InvalidSignature) as exc:
        raise ValueError("platform_preflight_signature_invalid") from exc

    return {
        "status": "caption_lane_platform_preflight_verified_read_only",
        "candidate_id": candidate_id,
        "channel_id": expected_channel_id,
        "candidate_sha256": record["candidate_sha256"],
        "video_sha256": record["video_sha256"],
        "captions_sha256": record["captions_sha256"],
        "serial_jit_gate_sha256": serial_jit_digest,
        "platform_duplicate_check": "clear",
        "platform_quota_and_spacing_check": "clear",
        "evidence_expires_at": expires.isoformat(),
        "production_approved": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
        "next_action": "dedicated_queue_writer_still_requires_separate_explicit_release",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--receipt", required=True)
    parser.add_argument("--trusted-public-key", required=True)
    parser.add_argument("--expected-channel-id", required=True)
    args = parser.parse_args(argv)
    key = Path(args.trusted_public_key).read_text(encoding="ascii").strip()
    result = verify_caption_lane_platform_preflight(
        bundle_dir=args.bundle, receipt_path=args.receipt,
        trusted_public_key=key, expected_channel_id=args.expected_channel_id,
    )
    print("ASTRA_CAPTION_LANE_PLATFORM_PREFLIGHT=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
