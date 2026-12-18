"""Strict validation for no-upload recovery of confirmed caption-lane uploads."""
from __future__ import annotations

import argparse
import json
import hashlib
import re
from pathlib import Path
from typing import Any, Mapping

from astra_v2.caption_lane_platform_preflight import verify_caption_lane_platform_preflight

_ATTEMPT_SCHEMA = "astra.caption.lane_upload_attempt.v1"
_RESULT_SCHEMA = "astra.caption.lane_upload_result.v1"
_SHA256 = re.compile(r"[0-9a-f]{64}")
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def validate_recovery_evidence(attempt: Mapping[str, Any], result: Mapping[str, Any]) -> dict[str, str]:
    """Return normalized identity only when retained evidence proves one confirmed upload."""
    if not isinstance(attempt, Mapping) or not isinstance(result, Mapping):
        raise ValueError("recovery_evidence_must_be_objects")
    if attempt.get("schema") != _ATTEMPT_SCHEMA:
        raise ValueError("attempt_schema_invalid")
    if attempt.get("status") != "attempt_consumed_before_upload_call":
        raise ValueError("attempt_not_consumed_before_upload")
    if attempt.get("automatic_retry") is not False:
        raise ValueError("attempt_retry_flag_invalid")
    if result.get("schema") != _RESULT_SCHEMA:
        raise ValueError("result_schema_invalid")
    if result.get("status") != "public_upload_confirmed" or result.get("published") is not True:
        raise ValueError("result_not_confirmed_public")
    if result.get("privacy_status") != "public" or result.get("upload_status") != "processed":
        raise ValueError("result_not_confirmed_public_and_processed")
    if result.get("automatic_retry") is not False:
        raise ValueError("result_retry_flag_invalid")

    identities: dict[str, str] = {}
    for field in ("attempt_id", "candidate_id", "channel_id"):
        left, right = attempt.get(field), result.get(field)
        if not isinstance(left, str) or not left.strip() or left != right:
            raise ValueError("attempt_result_identity_mismatch:" + field)
        identities[field] = left

    digest = attempt.get("video_sha256")
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise ValueError("attempt_media_digest_invalid")
    video_id = result.get("video_id")
    if not isinstance(video_id, str) or not _VIDEO_ID.fullmatch(video_id):
        raise ValueError("confirmed_video_id_invalid")
    expected_url = "https://www.youtube.com/watch?v=" + video_id
    if result.get("url") != expected_url:
        raise ValueError("confirmed_video_url_mismatch")
    identities["video_id"] = video_id
    identities["video_sha256"] = digest
    identities["url"] = expected_url
    return identities


def read_recovery_evidence(attempt_path: str | Path, result_path: str | Path) -> dict[str, str]:
    paths = (Path(attempt_path), Path(result_path))
    values = []
    for path in paths:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
            raise ValueError("required_retained_upload_evidence_missing_or_invalid")
        try:
            values.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError("retained_upload_evidence_unreadable") from exc
    return validate_recovery_evidence(values[0], values[1])


def validate_preflight_binding(identity, platform, bundle_dir):
    root = Path(bundle_dir)
    if platform.get("candidate_id") != identity["candidate_id"]:
        raise ValueError("recovery_preflight_candidate_mismatch")
    if platform.get("channel_id") != identity["channel_id"]:
        raise ValueError("recovery_preflight_channel_mismatch")
    if platform.get("video_sha256") != identity["video_sha256"]:
        raise ValueError("recovery_preflight_video_digest_mismatch")
    expected = {
        "candidate_sha256": root / "candidate.json",
        "video_sha256": root / "rayvan-short.mp4",
        "captions_sha256": root / "rayvan-short.captions.json",
    }
    for field, path in expected.items():
        if path.is_symlink() or not path.is_file():
            raise ValueError("recovery_preflight_media_missing:" + field)
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != platform.get(field):
            raise ValueError("recovery_preflight_media_digest_mismatch:" + field)
    return True



def validate_fresh_snapshot_binding(identity, report_path, bundle_dir, platform):
    """Validate retained fresh-admission metadata before recovery reconciliation."""
    path = Path(report_path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise ValueError("recovery_fresh_preflight_missing_or_invalid")
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("recovery_fresh_preflight_unreadable") from exc
    if not isinstance(report, dict) or report.get("schema") != "astra.caption.lane_fresh_preflight.v1":
        raise ValueError("recovery_fresh_preflight_schema_invalid")
    if report.get("candidate_id") != identity["candidate_id"]:
        raise ValueError("recovery_fresh_preflight_candidate_mismatch")
    snapshot = report.get("snapshot")
    if not isinstance(snapshot, dict) or snapshot.get("source_branch") != "astra-state":
        raise ValueError("recovery_fresh_preflight_state_branch_invalid")
    if not isinstance(snapshot.get("source_commit"), str) or not re.fullmatch(r"[0-9a-f]{40}", snapshot["source_commit"]):
        raise ValueError("recovery_fresh_preflight_state_commit_invalid")
    if not isinstance(snapshot.get("sha256"), str) or not _SHA256.fullmatch(snapshot["sha256"]):
        raise ValueError("recovery_fresh_preflight_state_digest_invalid")
    projection_path = Path(bundle_dir) / "publisher-candidate-projection.json"
    if projection_path.is_symlink() or not projection_path.is_file() or projection_path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("recovery_projection_missing_or_invalid")
    projection_raw = projection_path.read_bytes()
    if not isinstance(report.get("projection_sha256"), str) or not _SHA256.fullmatch(report["projection_sha256"]):
        raise ValueError("recovery_fresh_preflight_projection_digest_invalid")
    if hashlib.sha256(projection_raw).hexdigest() != report["projection_sha256"]:
        raise ValueError("recovery_fresh_preflight_projection_digest_mismatch")
    try:
        projection = json.loads(projection_raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("recovery_projection_unreadable") from exc
    if (not isinstance(projection, dict)
            or projection.get("schema") != "astra.caption.publisher_candidate_projection.v1"
            or projection.get("candidate_id") != identity["candidate_id"]):
        raise ValueError("recovery_projection_candidate_mismatch")
    for field in ("candidate_sha256", "video_sha256", "captions_sha256"):
        if projection.get(field) != platform.get(field):
            raise ValueError("recovery_projection_platform_digest_mismatch:" + field)
    return {"source_commit": snapshot["source_commit"], "state_sha256": snapshot["sha256"]}

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--platform-receipt", required=True)
    parser.add_argument("--fresh-preflight", required=True)
    parser.add_argument("--trusted-public-key", required=True)
    parser.add_argument("--expected-channel-id", required=True)
    args = parser.parse_args()
    identity = read_recovery_evidence(args.attempt, args.result)
    key = Path(args.trusted_public_key).read_text(encoding="ascii").strip()
    platform = verify_caption_lane_platform_preflight(
        bundle_dir=args.bundle, receipt_path=args.platform_receipt,
        trusted_public_key=key, expected_channel_id=args.expected_channel_id,
        historical=True,
    )
    validate_preflight_binding(identity, platform, args.bundle)
    validate_fresh_snapshot_binding(identity, args.fresh_preflight, args.bundle, platform)
    print("ASTRA_CAPTION_RECOVERY_EVIDENCE=confirmed_and_bound_to_signed_preflight")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
