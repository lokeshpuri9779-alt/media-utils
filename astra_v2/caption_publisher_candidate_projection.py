"""Read-only projection of a reviewed caption bundle into ASTRA publisher fields.

The projection never marks a candidate ready, writes a publisher queue, or uploads.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from astra_v2.caption_production_approval import verify_caption_production_approval
from astra_v2.publication_quality import publication_rejection
from astra_v2.caption_scene_mapping import scene_caption_mapping_report


def _read(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("caption_projection_input_invalid:" + path.name) from exc
    if not isinstance(value, dict):
        raise ValueError("caption_projection_input_invalid:" + path.name)
    return value


def build_caption_publisher_candidate_projection(
    *, bundle_dir, independent_public_key, editorial_public_key,
    qa_registry_path, qa_public_key, production_public_key, output_path=None,
):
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
    candidate_id = str(candidate.get("content_id") or "").strip()
    title = str(candidate.get("title") or "").strip()
    premise = " ".join(str(candidate.get("premise") or "").split())
    question = " ".join(str(candidate.get("question") or "").split())
    if (candidate_id != verified.get("candidate_id") or not title
            or not premise or not question.endswith("?")):
        raise ValueError("caption_candidate_metadata_incomplete")
    if candidate.get("approved") is not False or candidate.get("production_ready") is not False or candidate.get("published") is not False:
        raise ValueError("caption_source_candidate_must_remain_unapproved")
    media_path = root / "rayvan-short.mp4"
    if not media_path.is_file() or media_path.stat().st_size < 1024:
        raise ValueError("caption_projection_media_missing_or_too_small")

    research_sources = candidate.get("research_sources", [])
    if not isinstance(research_sources, list):
        raise ValueError("caption_candidate_research_sources_invalid")
    description = candidate.get("description")
    description_source = "candidate_description"
    if not isinstance(description, str) or not description.strip():
        description = premise + "\n\nQuestion: " + question
        description_source = "derived_from_reviewed_premise_and_question"
    description = description.strip()
    if not description or len(description) > 5000:
        raise ValueError("caption_candidate_description_invalid")

    caption_qa = verified.get("caption_qa")
    sidecar = _read(root / "rayvan-short.captions.json")
    scene_mapping = scene_caption_mapping_report(candidate, sidecar)
    scene_coverage_complete = (
        scene_mapping["complete"] is True
        and isinstance(caption_qa, dict)
        and caption_qa.get("scene_coverage_complete") is True
        and caption_qa.get("scene_count") == scene_mapping["scene_count"]
    )
    if (not isinstance(caption_qa, dict) or caption_qa.get("status") != "pass"
            or caption_qa.get("burned_in") is not True
            or caption_qa.get("coverage_scope") != "whole_video_caption_track"
            or caption_qa.get("caption_coverage_complete") is not True
            or type(caption_qa.get("caption_phrases")) is not int
            or caption_qa.get("caption_phrases") < 1
            or type(caption_qa.get("covered_words")) is not int
            or caption_qa.get("covered_words") < 1
            or caption_qa.get("failures") != []):
        raise ValueError("caption_render_qa_not_verified")

    # "nonfiction" is an internal ASTRA genre marker, not a YouTube category ID.
    # This avoids incorrectly routing quizzes/explainers through fiction rendering.
    publisher_candidate = {
        "content_id": candidate_id,
        "title": title,
        "description": description,
        "genre": "nonfiction",
        "format": "short",
        "renderer": "caption_only",
        "synthetic": True,
        "media": "rayvan-short.mp4",
        "caption_qa": caption_qa,
        "content_lane": candidate.get("content_type"),
        "research_sources": research_sources,
        "production_ready": False,
        "approved": False,
        "published": False,
    }
    publication_block = publication_rejection(publisher_candidate)
    if publication_block != "not_production_ready":
        raise ValueError("caption_projection_unexpected_publication_gate:" + str(publication_block))

    report = {
        "schema": "astra.caption.publisher_candidate_projection.v1",
        "candidate_id": candidate_id,
        "candidate_sha256": verified["candidate_sha256"],
        "video_sha256": verified["video_sha256"],
        "captions_sha256": verified["captions_sha256"],
        "publisher_candidate_projection": publisher_candidate,
        "description_source": description_source,
        "research_source_count": len(research_sources),
        "genre_mapping_basis": "nonfiction_caption_lane_not_youtube_category",
        "publisher_required_fields_present": {
            key: publisher_candidate.get(key) is not None
            for key in ("content_id", "title", "description", "genre", "format",
                        "renderer", "synthetic", "media", "caption_qa")
        } | {"caption_qa.scene_coverage_complete": scene_coverage_complete},
        "publication_rejection": publication_block,
        "metadata_review_required": True,
        "production_approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
        "live_duplicate_history_checked": False,
        "daily_quota_checked": False,
        "minimum_upload_spacing_checked": False,
        "queue_compatibility": {
            "studio_preload_route_required": False,
            "caption_only_nonfiction_route_exists": True,
            "caption_lane_queue_preview_supported": True,
            "snapshot_admission_preflight_supported": True,
            "signed_platform_preflight_supported": True,
            "queue_write_preview_supported": True,
            "single_upload_authorization_supported": True,
            "persistent_queue_writer_implemented": False,
            "queue_write_preview_is_not_a_queue_write": True,
            "live_duplicate_quota_and_spacing_recheck_required": True,
            "one_upload_authorization_required": True,
            "blockers": [
                "persistent_queue_writer_not_implemented; current_supported_route_is_signed_one_shot_release",
                "trusted_reviewer_keys_and_human_signatures_required",
                "fresh_channel_locked_platform_preflight_and_single_upload_authorization_required",
            ] + ([] if scene_coverage_complete else [
                "scene_caption_mapping_and_independent_av_scene_coverage_attestation_required",
            ]),
        },
        "next_action": "assemble_the_verified_signed_bundle_and_run_caption_lane_dry_run_before_any_separately_authorized_one_shot_upload",
    }
    output = Path(output_path) if output_path else root / "publisher-candidate-projection.json"
    if output.resolve() != (root / "publisher-candidate-projection.json").resolve():
        raise ValueError("caption_projection_must_stay_inside_bundle")
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {
        "status": "publisher_candidate_projection_created_not_publishable",
        "candidate_id": candidate_id,
        "projection_sha256": hashlib.sha256(
            json.dumps(report, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":")).encode("utf-8")
        ).hexdigest(),
        "publication_rejection": publication_block,
        "production_ready": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--independent-public-key", required=True)
    parser.add_argument("--editorial-public-key", required=True)
    parser.add_argument("--qa-registry", required=True)
    parser.add_argument("--qa-public-key", required=True)
    parser.add_argument("--production-public-key", required=True)
    args = parser.parse_args(argv)
    result = build_caption_publisher_candidate_projection(
        bundle_dir=args.bundle,
        independent_public_key=Path(args.independent_public_key).read_text(encoding="ascii").strip(),
        editorial_public_key=Path(args.editorial_public_key).read_text(encoding="ascii").strip(),
        qa_registry_path=args.qa_registry,
        qa_public_key=Path(args.qa_public_key).read_text(encoding="ascii").strip(),
        production_public_key=Path(args.production_public_key).read_text(encoding="ascii").strip(),
    )
    print("ASTRA_CAPTION_PUBLISHER_CANDIDATE_PROJECTION=" +
          json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
