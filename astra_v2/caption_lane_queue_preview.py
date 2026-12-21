"""Build a non-mutating release-envelope preview for the caption-only lane.

This is the boundary between reviewed caption bundles and a future dedicated
caption queue. It never writes queue/state, authorizes production, or publishes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from astra_v2.caption_admission_preflight import evaluate_caption_admission
from astra_v2.caption_production_approval import verify_caption_production_approval

SCHEMA = "astra.caption.lane_queue_preview.v1"
BRIDGE_SCHEMA = "astra.caption.projection_admission_bridge.v1"
PROJECTION_SCHEMA = "astra.caption.publisher_candidate_projection.v1"


def _read_json(path: Path, label: str) -> tuple[dict, bytes]:
    if path.is_symlink() or not path.is_file():
        raise ValueError(label + "_missing_or_symlink")
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(label + "_invalid") from exc
    if not isinstance(value, dict):
        raise ValueError(label + "_invalid")
    return value, raw


def build_caption_lane_queue_preview(
    *, bundle_dir, durable_state_path, independent_public_key,
    editorial_public_key, qa_registry_path, qa_public_key,
    production_public_key, now=None, output_path=None,
):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("preview_now_must_be_timezone_aware")
    root = Path(bundle_dir).resolve()

    verified = verify_caption_production_approval(
        bundle_dir=root,
        independent_public_key=independent_public_key,
        editorial_public_key=editorial_public_key,
        qa_registry_path=qa_registry_path,
        qa_public_key=qa_public_key,
        production_public_key=production_public_key,
    )
    if verified.get("verified") is not True:
        raise ValueError("caption_production_integration_receipt_not_verified")
    caption_qa = verified.get("caption_qa")
    if (not isinstance(caption_qa, dict)
            or caption_qa.get("scene_coverage_complete") is not True
            or type(caption_qa.get("scene_count")) is not int
            or caption_qa.get("scene_count") < 1):
        raise ValueError("caption_lane_scene_coverage_not_verified")
    if any(verified.get(key) is not False for key in (
        "production_approved", "production_ready", "publisher_eligible",
        "queue_written", "published",
    )):
        raise ValueError("caption_integration_receipt_must_remain_non_publishable")

    projection, projection_raw = _read_json(
        root / "publisher-candidate-projection.json", "caption_projection")
    if projection.get("schema") != PROJECTION_SCHEMA:
        raise ValueError("caption_projection_schema_invalid")
    for field in ("candidate_sha256", "video_sha256", "captions_sha256"):
        if projection.get(field) != verified.get(field):
            raise ValueError("caption_projection_signed_evidence_mismatch:" + field)
    if projection.get("candidate_id") != verified.get("candidate_id"):
        raise ValueError("caption_projection_signed_candidate_mismatch")
    for field in ("production_approved", "production_ready", "publisher_eligible",
                  "queue_written", "published", "live_duplicate_history_checked",
                  "daily_quota_checked", "minimum_upload_spacing_checked"):
        if projection.get(field) is not False:
            raise ValueError("caption_projection_must_remain_non_publishable:" + field)

    bridge, _ = _read_json(
        root / "projection-admission-preflight.json", "caption_admission_bridge")
    if bridge.get("schema") != BRIDGE_SCHEMA or bridge.get("snapshot_only") is not True:
        raise ValueError("caption_admission_bridge_invalid")
    if bridge.get("projection_sha256") != hashlib.sha256(projection_raw).hexdigest():
        raise ValueError("caption_admission_projection_digest_mismatch")

    state, state_raw = _read_json(Path(durable_state_path), "durable_publisher_state")
    state_digest = hashlib.sha256(state_raw).hexdigest()
    if bridge.get("durable_state_snapshot_sha256") != state_digest:
        raise ValueError("caption_admission_state_snapshot_changed")
    candidate = projection.get("publisher_candidate_projection")
    if not isinstance(candidate, dict):
        raise ValueError("caption_projected_candidate_missing")
    if candidate.get("caption_qa") != caption_qa:
        raise ValueError("caption_projection_scene_qa_mismatch")

    # Re-run the admission contract against the exact snapshot now, rather
    # than trusting a stale pass result copied into the bridge report.
    admission = evaluate_caption_admission(candidate=candidate, durable_state=state, now=now)
    if admission.get("admission_preflight") != "pass":
        raise ValueError("caption_lane_admission_blocked:" + str(admission.get("reason")))
    if bridge.get("admission_preflight", {}).get("admission_preflight") != "pass":
        raise ValueError("caption_bridge_preflight_not_passed")

    candidate_id = candidate.get("content_id")
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        raise ValueError("caption_candidate_content_id_missing")
    description_lines = [
        line for line in str(candidate.get("description") or "").splitlines()
        if not line.startswith("ASTRA-ID:")
    ]
    description = "\n".join(line for line in description_lines if line.strip()).rstrip()
    description = "\n".join(part for part in (description, "ASTRA-ID:" + candidate_id) if part)

    preview = {
        "schema": SCHEMA,
        "candidate_id": candidate_id,
        "queue_record_preview": {
            "content_id": candidate_id,
            "title": candidate["title"],
            "description": description,
            "genre": "nonfiction",
            "format": "short",
            "renderer": "caption_only",
            "synthetic": True,
            "media": candidate["media"],
            "caption_qa": candidate["caption_qa"],
            "content_lane": candidate.get("content_lane"),
            "research_sources": candidate.get("research_sources", []),
        },
        "evidence": {
            "projection_sha256": hashlib.sha256(projection_raw).hexdigest(),
            "durable_state_snapshot_sha256": state_digest,
            "candidate_sha256": verified["candidate_sha256"],
            "video_sha256": verified["video_sha256"],
            "captions_sha256": verified["captions_sha256"],
            "signed_production_integration_receipt_verified": True,
            "snapshot_admission_preflight": "pass",
        },
        "lane": "caption_only_nonfiction",
        "release_authorization_required": True,
        "release_authorized": False,
        "fresh_live_duplicate_check_required": True,
        "fresh_live_quota_and_spacing_check_required": True,
        "production_approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
    }

    output = Path(output_path) if output_path else root / "caption-lane-queue-preview.json"
    if output.resolve() != (root / "caption-lane-queue-preview.json").resolve():
        raise ValueError("caption_lane_preview_output_must_stay_inside_bundle")
    if output.is_symlink():
        raise ValueError("caption_lane_preview_output_must_not_be_symlink")
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(preview, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {
        "status": "caption_lane_queue_preview_created_not_enqueued",
        "candidate_id": candidate["content_id"],
        "snapshot_admission_preflight": "pass",
        "release_authorized": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--durable-state-snapshot", required=True)
    parser.add_argument("--independent-public-key", required=True)
    parser.add_argument("--editorial-public-key", required=True)
    parser.add_argument("--qa-registry", required=True)
    parser.add_argument("--qa-public-key", required=True)
    parser.add_argument("--production-public-key", required=True)
    args = parser.parse_args(argv)
    result = build_caption_lane_queue_preview(
        bundle_dir=args.bundle,
        durable_state_path=args.durable_state_snapshot,
        independent_public_key=Path(args.independent_public_key).read_text(encoding="ascii").strip(),
        editorial_public_key=Path(args.editorial_public_key).read_text(encoding="ascii").strip(),
        qa_registry_path=args.qa_registry,
        qa_public_key=Path(args.qa_public_key).read_text(encoding="ascii").strip(),
        production_public_key=Path(args.production_public_key).read_text(encoding="ascii").strip(),
    )
    print("ASTRA_CAPTION_LANE_QUEUE_PREVIEW=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
