"""Low-water controller for ASTRA's review-only story proposal catalogue.

This controller never approves, renders, or publishes stories. It prevents
unbounded proposal growth while keeping a durable candidate runway available.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path


def decide(status_path: str | Path, *, low_water: int = 5000,
           target: int = 8000) -> dict:
    """Return a fail-closed replenishment decision from the last audited status.

    Missing status triggers one bounded replenishment batch so a new installation
    can bootstrap. Malformed status raises instead of guessing that the catalogue
    is empty. Counts are review-only candidates, never production approvals.
    """
    if low_water < 0 or target <= low_water:
        raise ValueError("target must be greater than a non-negative low_water mark")
    path = Path(status_path)
    if not path.is_file():
        return {
            "schema_version": 1,
            "decision": "replenish",
            "reason": "status_missing_bootstrap_one_bounded_batch",
            "eligible_unreviewed": None,
            "low_water": low_water,
            "target": target,
            "production_approved": 0,
            "publication_enabled": False,
        }
    try:
        status = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("invalid_catalogue_status") from exc
    if not isinstance(status, dict):
        raise ValueError("invalid_catalogue_status_shape")
    count = status.get("structurally_sound_unreviewed_count")
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        raise ValueError("invalid_structurally_sound_unreviewed_count")
    replenish = count < low_water
    return {
        "schema_version": 1,
        "decision": "replenish" if replenish else "hold",
        "reason": "below_low_water_mark" if replenish else "catalogue_at_or_above_low_water_mark",
        "eligible_unreviewed": count,
        "low_water": low_water,
        "target": target,
        "estimated_shortfall_to_target": max(0, target - count),
        "production_approved": 0,
        "publication_enabled": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", default="runtime-health/story_supply_status.json")
    parser.add_argument("--output", default="runtime-health/catalogue_replenishment_decision.json")
    parser.add_argument("--low-water", type=int, default=int(os.getenv("ASTRA_CATALOGUE_LOW_WATER", "5000")))
    parser.add_argument("--target", type=int, default=int(os.getenv("ASTRA_CATALOGUE_TARGET", "8000")))
    parser.add_argument("--github-output", default=os.getenv("GITHUB_OUTPUT"))
    args = parser.parse_args()
    result = decide(args.status, low_water=args.low_water, target=args.target)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as stream:
            stream.write("replenish=" + ("true" if result["decision"] == "replenish" else "false") + "\n")
            stream.write("reason=" + result["reason"] + "\n")
    print("ASTRA_CATALOGUE_REPLENISHMENT=" + json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
