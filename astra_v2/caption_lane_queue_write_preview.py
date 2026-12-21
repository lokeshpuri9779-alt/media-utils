"""Create a final, non-mutating caption queue-write preview.

This verifies fresh signed platform evidence and binds the exact candidate
package to a prospective queue record. It does NOT write a publisher queue or
state, approve production, dispatch a workflow, or publish.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path

from astra_v2.caption_lane_platform_preflight import (
    verify_caption_lane_platform_preflight,
)

SCHEMA = "astra.caption.lane_queue_write_preview.v1"
PREVIEW_SCHEMA = "astra.caption.lane_queue_preview.v1"


def _read_json(path: Path, label: str) -> tuple[dict, bytes]:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError(label + "_missing_or_invalid")
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(label + "_invalid") from exc
    if not isinstance(value, dict):
        raise ValueError(label + "_invalid")
    return value, raw


def build_caption_lane_queue_write_preview(
    *, bundle_dir, platform_receipt_path, platform_public_key,
    expected_channel_id, now=None, output_path=None,
):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("queue_write_preview_now_must_be_timezone_aware")
    now = now.astimezone(timezone.utc)
    root = Path(bundle_dir).resolve()
    preview, preview_raw = _read_json(
        root / "caption-lane-queue-preview.json", "caption_lane_preview")
    if preview.get("schema") != PREVIEW_SCHEMA:
        raise ValueError("caption_lane_preview_schema_invalid")
    if preview.get("lane") != "caption_only_nonfiction":
        raise ValueError("caption_lane_preview_lane_invalid")
    if preview.get("release_authorized") is not False:
        raise ValueError("caption_lane_preview_must_not_claim_release_authorization")
    if any(preview.get(key) is not False for key in (
        "production_approved", "production_ready", "publisher_eligible",
        "queue_written", "published",
    )):
        raise ValueError("caption_lane_preview_must_remain_non_publishable")
    record = preview.get("queue_record_preview")
    evidence = preview.get("evidence")
    if not isinstance(record, dict) or not isinstance(evidence, dict):
        raise ValueError("caption_lane_queue_record_or_evidence_missing")
    candidate_id = preview.get("candidate_id")
    if not isinstance(candidate_id, str) or record.get("content_id") != candidate_id:
        raise ValueError("caption_lane_queue_candidate_mismatch")
    if record.get("genre") != "nonfiction" or record.get("format") != "short" or record.get("renderer") != "caption_only":
        raise ValueError("caption_lane_queue_record_type_invalid")
    if record.get("content_lane") is None:
        raise ValueError("caption_lane_queue_record_content_lane_missing")
    caption_qa = record.get("caption_qa")
    if (not isinstance(caption_qa, dict)
            or caption_qa.get("scene_coverage_complete") is not True
            or type(caption_qa.get("scene_count")) is not int
            or caption_qa.get("scene_count") < 1):
        raise ValueError("caption_lane_scene_coverage_not_verified")

    verified = verify_caption_lane_platform_preflight(
        bundle_dir=root,
        receipt_path=platform_receipt_path,
        trusted_public_key=platform_public_key,
        expected_channel_id=expected_channel_id,
        now=now,
    )
    if verified.get("status") != "caption_lane_platform_preflight_verified_read_only":
        raise ValueError("platform_preflight_not_verified")
    if verified.get("candidate_id") != candidate_id:
        raise ValueError("platform_preflight_candidate_mismatch")
    if verified.get("channel_id") != expected_channel_id:
        raise ValueError("platform_preflight_channel_mismatch")
    if verified.get("platform_duplicate_check") != "clear" or verified.get("platform_quota_and_spacing_check") != "clear":
        raise ValueError("platform_preflight_not_clear")
    if any(verified.get(key) is not False for key in (
        "production_approved", "publisher_eligible", "queue_written", "published",
    )):
        raise ValueError("platform_preflight_must_remain_non_publishable")

    receipt_path = Path(platform_receipt_path)
    if receipt_path.is_symlink() or not receipt_path.is_file():
        raise ValueError("platform_preflight_receipt_missing_or_symlink")
    receipt_raw = receipt_path.read_bytes()
    result = {
        "schema": SCHEMA,
        "candidate_id": candidate_id,
        "channel_id": expected_channel_id,
        "queue_record": record,
        "evidence": {
            "queue_preview_sha256": hashlib.sha256(preview_raw).hexdigest(),
            "platform_receipt_sha256": hashlib.sha256(receipt_raw).hexdigest(),
            "candidate_sha256": evidence.get("candidate_sha256"),
            "video_sha256": evidence.get("video_sha256"),
            "captions_sha256": evidence.get("captions_sha256"),
            "platform_preflight_status": verified["status"],
            "platform_duplicate_check": "clear",
            "platform_quota_and_spacing_check": "clear",
            "platform_evidence_expires_at": verified["evidence_expires_at"],
        },
        "created_at": now.isoformat(),
        "requires_separate_live_queue_activation": True,
        "production_approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
        "next_action": "separate_explicit_activation_and_fresh_preflight_required_before_any_queue_write",
    }
    output = Path(output_path) if output_path else root / "caption-lane-queue-write-preview.json"
    if output.resolve() != (root / "caption-lane-queue-write-preview.json").resolve():
        raise ValueError("queue_write_preview_output_must_stay_inside_bundle")
    if output.is_symlink():
        raise ValueError("queue_write_preview_output_must_not_be_symlink")
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {
        "status": "caption_lane_queue_write_preview_created_not_enqueued",
        "candidate_id": candidate_id,
        "platform_preflight": "verified",
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--platform-receipt", required=True)
    parser.add_argument("--platform-public-key", required=True)
    parser.add_argument("--expected-channel-id", required=True)
    args = parser.parse_args(argv)
    key = Path(args.platform_public_key).read_text(encoding="ascii").strip()
    result = build_caption_lane_queue_write_preview(
        bundle_dir=args.bundle,
        platform_receipt_path=args.platform_receipt,
        platform_public_key=key,
        expected_channel_id=args.expected_channel_id,
    )
    print("ASTRA_CAPTION_LANE_QUEUE_WRITE_PREVIEW=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
