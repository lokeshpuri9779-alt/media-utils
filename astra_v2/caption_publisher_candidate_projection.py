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
    if (not isinstance(caption_qa, dict) or caption_qa.get("status") != "pass"
            or caption_qa.get("burned_in") is not True
            or caption_qa.get("covered_scenes") != caption_qa.get("scene_count")
            or int(caption_qa.get("covered_words") or 0) < 1):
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
        },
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
            "trusted_preload_workflows": [
                "ASTRA V2 - Preload Approved Videos",
                "ASTRA V2 - Long-form Preload",
            ],
            "caption_workflow_trusted": False,
            "short_preparation_requires_studio_story_context": True,
            "caption_lane_has_studio_story_context": False,
            "strict_independent_video_review_accepts_only_fiction_shorts": True,
            "strict_studio_preload_settings_may_reject_caption_only_renderer": True,
            "publisher_independent_review_gate_supports_only_fiction_shorts": True,
            "publisher_queue_integration_ready": False,
            "blockers": [
                "caption_review_workflow_is_not_in_preload_trusted_source_allowlist",
                "short_preload_prepare_path_requires_studio_approved_story_context",
                "strict_independent_video_review_path_only_accepts_fiction_shorts",
                "publisher_run_independent_review_gate_only_supports_fiction_shorts",
                "caption_only_renderer_needs_explicit_non_studio_queue_path",
                "explicit_release_authorization_and_fresh_live_preflight_required",
            ],
        },
        "next_action": "design_separate_caption_queue_path_without_changing_studio_route",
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
