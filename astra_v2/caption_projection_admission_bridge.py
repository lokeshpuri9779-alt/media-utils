"""Join signed caption projection and snapshot admission checks without release.

This bridge is deliberately read-only. It never writes publisher state, queues,
approves production, or publishes. A passing result is only a preflight report.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path

from astra_v2.caption_admission_preflight import evaluate_caption_admission
from astra_v2.caption_production_approval import verify_caption_production_approval

SCHEMA = "astra.caption.projection_admission_bridge.v1"
HASH_RE = re.compile(r"[0-9a-f]{64}")


def _read_json(path: Path, label: str) -> tuple[dict, bytes]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(label + "_invalid") from exc
    if not isinstance(value, dict):
        raise ValueError(label + "_invalid")
    return value, raw


def build_caption_projection_admission_bridge(
    *, bundle_dir, durable_state_path, independent_public_key, editorial_public_key,
    qa_registry_path, qa_public_key, production_public_key, now=None, output_path=None,
):
    root = Path(bundle_dir).resolve()
    # Re-verify the signed four-person receipt; projection hash strings alone
    # are not a trust root and can be rewritten by whoever edits the bundle.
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
    if any(verified.get(key) is not False for key in (
        "production_approved", "production_ready", "publisher_eligible",
        "queue_written", "published",
    )):
        raise ValueError("caption_integration_receipt_must_remain_non_publishable")
    projection_path = root / "publisher-candidate-projection.json"
    if projection_path.is_symlink() or not projection_path.is_file():
        raise ValueError("caption_projection_missing_or_symlink")
    projection, projection_raw = _read_json(projection_path, "caption_projection")
    if projection.get("schema") != "astra.caption.publisher_candidate_projection.v1":
        raise ValueError("caption_projection_schema_invalid")
    if projection.get("publication_rejection") != "not_production_ready":
        raise ValueError("caption_projection_publication_gate_unexpected")

    for field in ("production_approved", "production_ready", "publisher_eligible",
                  "queue_written", "published", "live_duplicate_history_checked",
                  "daily_quota_checked", "minimum_upload_spacing_checked"):
        if projection.get(field) is not False:
            raise ValueError("caption_projection_must_remain_non_publishable:" + field)

    for field in ("candidate_sha256", "video_sha256", "captions_sha256"):
        if not isinstance(projection.get(field), str) or not HASH_RE.fullmatch(projection[field]):
            raise ValueError("caption_projection_hash_invalid:" + field)
        if projection[field] != verified.get(field):
            raise ValueError("caption_projection_signed_evidence_mismatch:" + field)
    if projection.get("candidate_id") != verified.get("candidate_id"):
        raise ValueError("caption_projection_signed_candidate_mismatch")

    required = projection.get("publisher_required_fields_present")
    if not isinstance(required, dict) or any(required.get(k) is not True for k in (
        "content_id", "title", "description", "genre", "format", "renderer",
        "synthetic", "media", "caption_qa", "caption_qa.scene_coverage_complete",
    )):
        raise ValueError("caption_projection_required_fields_incomplete")

    candidate = projection.get("publisher_candidate_projection")
    if not isinstance(candidate, dict):
        raise ValueError("caption_projected_candidate_missing")
    if (candidate.get("content_id") != projection.get("candidate_id")
            or candidate.get("format") != "short"
            or candidate.get("renderer") != "caption_only"
            or candidate.get("genre") != "nonfiction"
            or candidate.get("synthetic") is not True):
        raise ValueError("caption_projected_candidate_identity_mismatch")
    for field in ("approved", "production_ready", "published"):
        if candidate.get(field) is not False:
            raise ValueError("caption_projected_candidate_must_remain_review_only:" + field)

    signed_caption_qa = verified.get("caption_qa")
    if (not isinstance(signed_caption_qa, dict)
            or signed_caption_qa.get("scene_coverage_complete") is not True
            or type(signed_caption_qa.get("scene_count")) is not int
            or signed_caption_qa.get("scene_count") < 1
            or candidate.get("caption_qa") != signed_caption_qa):
        raise ValueError("caption_projection_scene_qa_not_bound_to_signed_receipt")

    state_path = Path(durable_state_path)
    if state_path.is_symlink() or not state_path.is_file():
        raise ValueError("durable_publisher_state_missing_or_symlink")
    state, state_raw = _read_json(state_path, "durable_publisher_state")
    preflight = evaluate_caption_admission(
        candidate=candidate, durable_state=state, now=now,
    )
    report = {
        "schema": SCHEMA,
        "candidate_id": candidate["content_id"],
        "projection_sha256": hashlib.sha256(projection_raw).hexdigest(),
        "durable_state_snapshot_sha256": hashlib.sha256(state_raw).hexdigest(),
        "admission_preflight": preflight,
        "snapshot_only": True,
        "live_duplicate_history_checked": False,
        "live_quota_checked": False,
        "fresh_live_preflight_required": True,
        "production_approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
    }
    output = Path(output_path) if output_path else root / "projection-admission-preflight.json"
    if output.resolve() != (root / "projection-admission-preflight.json").resolve():
        raise ValueError("caption_bridge_output_must_stay_inside_bundle")
    if output.is_symlink():
        raise ValueError("caption_bridge_output_must_not_be_symlink")
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(report, sort_keys=True, indent=2) + "\n")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {
        "status": "caption_projection_admission_preflight_created",
        "candidate_id": candidate["content_id"],
        "admission_preflight": preflight["admission_preflight"],
        "reason": preflight["reason"],
        "production_ready": False,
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
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    result = build_caption_projection_admission_bridge(
        bundle_dir=args.bundle,
        durable_state_path=args.durable_state_snapshot,
        independent_public_key=Path(args.independent_public_key).read_text(encoding="ascii").strip(),
        editorial_public_key=Path(args.editorial_public_key).read_text(encoding="ascii").strip(),
        qa_registry_path=args.qa_registry,
        qa_public_key=Path(args.qa_public_key).read_text(encoding="ascii").strip(),
        production_public_key=Path(args.production_public_key).read_text(encoding="ascii").strip(),
        output_path=args.output,
    )
    print("ASTRA_CAPTION_PROJECTION_ADMISSION_BRIDGE=" +
          json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
