"""Build a fail-closed, non-publishing intake index from ASTRA caption batch artifacts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

LANES = {
    "brain_puzzle", "science_explained", "india_gk", "money_business",
    "mystery", "geography_gk", "psychology", "what_if", "trending_topics",
}
MAX_VIDEO_BYTES = 250 * 1024 * 1024


def _read_json(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size <= 0:
        raise ValueError("missing_or_unsafe:" + path.name)
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("invalid_json_object:" + path.name)
    return value


def inspect_bundle(bundle: Path, expected_lane: str) -> dict:
    if expected_lane not in LANES:
        raise ValueError("unknown_lane")
    candidate = _read_json(bundle / "candidate.json")
    review = _read_json(bundle / "rayvan-short.review.json")
    captions = _read_json(bundle / "rayvan-short.captions.json")
    video = bundle / "rayvan-short.mp4"
    if video.is_symlink() or not video.is_file() or not 1024 <= video.stat().st_size <= MAX_VIDEO_BYTES:
        raise ValueError("video_missing_unsafe_or_out_of_bounds")
    if candidate.get("kind") != "github_local_caption_content":
        raise ValueError("candidate_kind_mismatch")
    if candidate.get("content_type") != expected_lane:
        raise ValueError("candidate_lane_mismatch")
    content_id = candidate.get("content_id")
    if not isinstance(content_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", content_id):
        raise ValueError("candidate_identity_invalid")
    if not isinstance(candidate.get("title"), str) or not candidate["title"].strip():
        raise ValueError("candidate_title_missing")
    if review.get("candidate_id") != content_id:
        raise ValueError("candidate_review_identity_mismatch")
    for field in ("approved", "production_ready", "published"):
        if candidate.get(field) is not False or review.get(field) is not False:
            raise ValueError("review_only_flags_must_remain_false:" + field)
    render = review.get("render")
    if not isinstance(render, dict) or render.get("quality_check") != "passed":
        raise ValueError("renderer_quality_not_passed")
    if render.get("published") is not False or render.get("resolution") != "1080x1920":
        raise ValueError("render_not_verified_unpublished_portrait")
    if render.get("burned_in_captions") is not True or render.get("caption_coverage_complete") is not True:
        raise ValueError("caption_coverage_not_verified")
    if captions.get("burned_in") is not True or captions.get("caption_coverage_complete") is not True:
        raise ValueError("caption_sidecar_not_verified")
    if not isinstance(captions.get("captions"), list) or not captions["captions"]:
        raise ValueError("caption_sidecar_empty")
    if captions.get("fps") != 30:
        raise ValueError("caption_fps_invalid")
    sources = candidate.get("research_sources", [])
    if not isinstance(sources, list):
        raise ValueError("research_sources_invalid")
    evidence = candidate.get("editorial_evidence") or {}
    if not isinstance(evidence, dict):
        raise ValueError("editorial_evidence_invalid")
    claim_sensitive = (
        evidence.get("classification") == "claim_sensitive_lane"
        or evidence.get("human_fact_check_required") is True
        or expected_lane in {"trending_topics", "india_gk", "money_business", "science_explained", "geography_gk"}
    )
    return {
        "lane": expected_lane,
        "content_id": candidate.get("content_id"),
        "title": candidate.get("title"),
        "candidate_file": "candidate.json",
        "video_file": "rayvan-short.mp4",
        "video_bytes": video.stat().st_size,
        "source_count": len(sources),
        "source_context_status": evidence.get("source_context_status", "not_asserted"),
        "claim_sensitive": claim_sensitive,
        "intake_status": "awaiting_human_fact_check" if claim_sensitive else "awaiting_editorial_review",
        "renderer_gate": "passed",
        "caption_coverage_gate": "passed",
        "independent_full_video_review": "pending",
        "editorial_signoff": "pending",
        "production_approval": False,
        "production_ready": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
    }


def build_intake(root: Path, source_run_id: str) -> dict:
    if not re.fullmatch(r"[1-9][0-9]{0,19}", str(source_run_id)):
        raise ValueError("invalid_source_run_id")
    accepted, rejected = [], []
    for lane in sorted(LANES):
        matches = sorted(root.glob(f"astra-short-{lane}-*/candidate.json"))
        if not matches:
            continue
        # A lane artifact is unique per source run; ambiguity is a hard failure.
        if len(matches) != 1:
            rejected.append({"lane": lane, "reason": "ambiguous_lane_artifacts"})
            continue
        bundle = matches[0].parent
        try:
            accepted.append(inspect_bundle(bundle, lane))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            rejected.append({"lane": lane, "reason": str(exc)})
    return {
        "schema": "astra.caption.review_intake.v1",
        "source_run_id": str(source_run_id),
        "status": "review_intake_only",
        "candidate_count": len(accepted),
        "rejected_count": len(rejected),
        "candidates": accepted,
        "rejected": rejected,
        "publication_authority": False,
        "production_approval": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", required=True, type=Path)
    parser.add_argument("--source-run-id", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    result = build_intake(args.artifacts, args.source_run_id)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("status", "candidate_count", "rejected_count", "published")}, sort_keys=True))


if __name__ == "__main__":
    main()
