"""Fail-closed editorial revalidation immediately before caption rendering."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Executing a file under scripts/ sets sys.path[0] to that directory, not the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from astra_v2.github_local_story_generator import LANES, validate_lane_content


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
