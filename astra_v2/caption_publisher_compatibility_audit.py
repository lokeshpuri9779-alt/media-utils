"""Read-only audit of caption Shorts against the existing ASTRA publisher contract.

This module never promotes a candidate, mutates queue/history, reserves an ID,
or uploads media. A signed integration-review receipt is not release approval.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path

from astra_v2.caption_production_approval import verify_caption_production_approval
from astra_v2.caption_duration_profiles import LEGACY_REVIEW, PUBLISHER_SHORT, PROFILES


def _read(path: Path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("caption_compatibility_input_invalid:" + path.name) from exc
    if not isinstance(value, dict):
        raise ValueError("caption_compatibility_input_invalid:" + path.name)
    return value


def build_caption_publisher_compatibility_audit(
    *, bundle_dir, independent_public_key, editorial_public_key,
    qa_registry_path, qa_public_key, production_public_key, output_path=None,
):
    """Verify review evidence and report exact publisher blockers without promotion."""
    root = Path(bundle_dir)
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

    candidate = _read(root / "candidate.json")
    review = _read(root / "rayvan-short.review.json")
    sidecar = _read(root / "rayvan-short.captions.json")
    approval = _read(root / "production-approval.json")["record"]
    candidate_id = str(candidate.get("content_id") or "")
    if candidate_id != verified.get("candidate_id") or candidate_id != approval.get("candidate_id"):
        raise ValueError("caption_compatibility_candidate_identity_mismatch")
    duration_profile = verified.get("caption_duration_profile")
    if duration_profile not in PROFILES or approval.get("caption_duration_profile") != duration_profile:
        raise ValueError("caption_compatibility_duration_profile_mismatch")

    # Publisher release always requires >50 and <60 seconds. The selected
    # profile controls the renderer, aggregator and signed review handoff.
    profile_min, profile_max, profile_min_inclusive, profile_max_inclusive = PROFILES[duration_profile]
    publisher_required = {
        "content_id": bool(candidate_id),
        "title": bool(isinstance(candidate.get("title"), str) and candidate["title"].strip()),
        "description": bool(isinstance(candidate.get("description"), str) and candidate["description"].strip()),
        "genre": bool(isinstance(candidate.get("genre"), str) and candidate["genre"].strip()),
        "format": True,
        "renderer": True,
        "synthetic": type(candidate.get("synthetic")) is bool,
        "media": (root / "rayvan-short.mp4").is_file(),
        "production_ready": candidate.get("production_ready") is True,
        "caption_qa.status_pass": False,
        "caption_qa.burned_in_true": False,
        "caption_qa.scene_coverage_complete": False,
        "caption_qa.words_covered": False,
    }
    caption_rows = sidecar.get("captions")
    sidecar_nonempty = isinstance(caption_rows, list) and bool(caption_rows)
    render_info = review.get("render") if isinstance(review.get("render"), dict) else review
    observed_duration = render_info.get("duration_seconds")
    duration_valid = (
        isinstance(observed_duration, (int, float))
        and not isinstance(observed_duration, bool)
        and math.isfinite(float(observed_duration))
        and float(observed_duration) > 0
    )
    observed_duration = float(observed_duration) if duration_valid else None
    lower_ok = (lambda x: x >= profile_min) if profile_min_inclusive else (lambda x: x > profile_min)
    upper_ok = (lambda x: x <= profile_max) if profile_max_inclusive else (lambda x: x < profile_max)
    profile_duration_pass = bool(duration_valid and lower_ok(observed_duration) and upper_ok(observed_duration))
    publisher_duration_pass = bool(duration_valid and 50.0 < observed_duration < 60.0)
    duration_compatibility = {
        "profile": duration_profile,
        "observed_render_seconds": observed_duration,
        "renderer_contract_pass": profile_duration_pass,
        "review_handoff_contract_pass": profile_duration_pass,
        "publisher_contract_pass": publisher_duration_pass,
    }
    duration_contracts = {
        "candidate_generator_words": {"minimum": 65, "maximum": 85} if duration_profile == LEGACY_REVIEW else {"minimum": 100, "maximum": 120},
        "caption_renderer_seconds": {"minimum": profile_min, "maximum": profile_max,
                                     "minimum_inclusive": profile_min_inclusive,
                                     "maximum_inclusive": profile_max_inclusive},
        "batch_aggregator_seconds": {"minimum": profile_min, "maximum": profile_max,
                                     "minimum_inclusive": profile_min_inclusive,
                                     "maximum_inclusive": profile_max_inclusive},
        "signed_review_handoff_seconds": {"minimum": profile_min, "maximum": profile_max,
                                           "minimum_inclusive": profile_min_inclusive,
                                           "maximum_inclusive": profile_max_inclusive},
        "publisher_seconds": {"minimum_exclusive": 50.0, "maximum_exclusive": 60.0},
    }
    blockers = [
        "signed_decision_is_for_production_integration_not_release_authorization",
        "candidate_production_ready_is_not_true",
         "publisher_requires_burned_in_caption_qa_and_complete_scene_and_word_coverage",
        "caption_sidecar_presence_does_not_prove_burned_in_caption_qa",
        "fresh_publisher_duplicate_history_and_live_youtube_ids_not_checked_by_this_offline_audit",
        "daily_quota_and_minimum_upload_spacing_must_be_rechecked_at_release_time",
    ]
    if not publisher_duration_pass:
        blockers.append("publisher_requires_short_duration_strictly_between_50_and_60_seconds")
    if duration_profile != PUBLISHER_SHORT:
        blockers.append("selected_legacy_duration_profile_is_not_publisher_duration")
    if not profile_duration_pass:
        blockers.append("actual_render_duration_fails_selected_duration_profile")
    if not publisher_required["description"]:
        blockers.append("publisher_description_missing")
    if not publisher_required["genre"]:
        blockers.append("publisher_genre_missing")
    if not publisher_required["synthetic"]:
        blockers.append("publisher_synthetic_disclosure_flag_missing")
    if not sidecar_nonempty:
        blockers.append("caption_sidecar_empty_or_invalid")
    if not duration_valid:
        blockers.append("actual_render_duration_missing_or_invalid")
    elif not duration_compatibility["publisher_contract_pass"]:
        blockers.append("actual_render_duration_fails_publisher_50_to_60_contract")

    report = {
        "schema": "astra.caption.publisher_compatibility_audit.v1",
        "candidate_id": candidate_id,
        "caption_duration_profile": duration_profile,
        "verified_production_integration_receipt": True,
        "production_decision": approval.get("decision"),
        "publisher_required_fields_present": publisher_required,
        "duration_contracts": duration_contracts,
        "observed_duration_compatibility": duration_compatibility,
        "caption_sidecar_nonempty": sidecar_nonempty,
        "proposed_mapping_only": {
            "content_id": candidate_id,
            "title": candidate.get("title"),
            "description": candidate.get("description"),
            "genre": candidate.get("genre"),
            "format": "short",
            "renderer": "caption_only",
            "synthetic": candidate.get("synthetic"),
            "media": "rayvan-short.mp4",
            "caption_qa": None,
        },
        "blockers": blockers,
        "publisher_compatible": False,
        "production_approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
        "next_action": "resolve_contract_mismatches_then_run_fresh_release_preflight",
    }
    output = Path(output_path) if output_path else root / "publisher-compatibility-audit.json"
    if output.resolve() != (root / "publisher-compatibility-audit.json").resolve():
        raise ValueError("compatibility_audit_must_stay_inside_bundle")
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False) + "\\n")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--independent-public-key", required=True)
    parser.add_argument("--editorial-public-key", required=True)
    parser.add_argument("--qa-registry", required=True)
    parser.add_argument("--qa-public-key", required=True)
    parser.add_argument("--production-public-key", required=True)
    args = parser.parse_args(argv)
    result = build_caption_publisher_compatibility_audit(
        bundle_dir=args.bundle,
        independent_public_key=Path(args.independent_public_key).read_text(encoding="ascii").strip(),
        editorial_public_key=Path(args.editorial_public_key).read_text(encoding="ascii").strip(),
        qa_registry_path=args.qa_registry,
        qa_public_key=Path(args.qa_public_key).read_text(encoding="ascii").strip(),
        production_public_key=Path(args.production_public_key).read_text(encoding="ascii").strip(),
    )
    print("ASTRA_CAPTION_PUBLISHER_COMPATIBILITY_AUDIT=" +
          json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
