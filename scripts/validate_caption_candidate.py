"""Fail-closed editorial revalidation immediately before caption rendering."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

# Direct script execution sets sys.path[0] to scripts/, not the repository root.
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from astra_v2.caption_batch_aggregator import source_alignment_manifest
from astra_v2.github_local_story_generator import (
    LANES, validate_lane_content, validate_geography_source_alignment,
    validate_india_gk_source_alignment, validate_source_pack,
)


def validate_candidate_file(candidate_path: str | Path, expected_lane: str) -> dict:
    if expected_lane not in LANES:
        raise ValueError(f"Unsupported caption lane: {expected_lane}")
    path = Path(candidate_path)
    candidate = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(candidate, dict):
        raise ValueError("Caption candidate must be a JSON object")
    actual_lane = str(candidate.get("content_type") or "")
    if actual_lane != expected_lane:
        raise ValueError(
            f"Caption candidate lane mismatch: expected {expected_lane}, got {actual_lane or 'missing'}"
        )
    validate_lane_content(candidate, expected_lane)
    if expected_lane == "india_gk":
        sources = validate_source_pack(candidate.get("research_sources") or [], expected_lane)
        validate_india_gk_source_alignment(candidate, sources, expected_lane)
    if expected_lane == "geography_gk":
        sources = validate_source_pack(candidate.get("research_sources") or [], expected_lane)
        validate_geography_source_alignment(candidate, sources, expected_lane)
        manifest = source_alignment_manifest(candidate)
        if not manifest["all_factual_claims_have_candidate_source"]:
            raise ValueError(
                "geography_gk source alignment missing: one or more factual claims have no "
                "relevant publisher-summary candidate; replace unsupported claims or collect "
                "topic-matched sources. Lexical overlap is only a review aid, not fact verification."
            )
    return candidate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--lane", required=True, choices=sorted(LANES))
    args = parser.parse_args(argv)
    candidate = validate_candidate_file(args.candidate, args.lane)
    print(
        "ASTRA_RENDER_EDITORIAL_GATE=passed "
        f"lane={args.lane} content_id={candidate.get('content_id', 'missing')}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
