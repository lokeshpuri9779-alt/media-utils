"""Build one deterministic, review-only artwork queue from lane gap reports.

No provider calls, asset generation, approval, or publication are performed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from astra_v2.artwork_gap_image_queue import build_image_queue


def build_consolidated_image_queue(reports, require_all_lanes=False):
    """Merge validated lane queues by exact content identity and scene identity."""
    stories = {}
    seen_lanes = set()
    report_count = 0

    for report in reports:
        queue = build_image_queue(report)
        lane = report.get("lane")
        if type(lane) is not int or not 0 <= lane <= 8:
            raise ValueError("invalid_source_lane")
        if lane in seen_lanes:
            raise ValueError("duplicate_source_lane")
        seen_lanes.add(lane)
        report_count += 1

        for entry in queue["rewrites"]:
            content_id = entry["story"]["content_id"]
            existing = stories.get(content_id)
            if existing is None:
                existing = {
                    "status": "awaiting_independent_editorial_approval",
                    "story": entry["story"],
                    "gap_scene_ids": set(),
                    "source_lanes": set(),
                }
                stories[content_id] = existing
            elif existing["story"] != entry["story"]:
                raise ValueError("cross_lane_story_context_mismatch")

            existing["gap_scene_ids"].update(entry["gap_scene_ids"])
            existing["source_lanes"].add(lane)

    if require_all_lanes and seen_lanes != set(range(9)):
        raise ValueError("incomplete_lane_set")

    rewrites = []
    for content_id in sorted(stories):
        entry = stories[content_id]
        scene_ids = sorted(entry["gap_scene_ids"], key=lambda value: int(value))
        rewrites.append({
            "status": entry["status"],
            "story": entry["story"],
            "gap_scene_ids": scene_ids,
            "source_lanes": sorted(entry["source_lanes"]),
        })

    return {
        "schema_version": 1,
        "kind": "astra_consolidated_review_only_image_preproduction_queue",
        "source_lanes": sorted(seen_lanes),
        "source_report_count": report_count,
        "rewrites": rewrites,
        "queued_stories": len(rewrites),
        "automatic_generation": False,
        "automatic_approval": False,
        "publication_approval": False,
        "publication_triggered": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reports-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--require-all-lanes", action="store_true")
    args = parser.parse_args()

    reports_dir = Path(args.reports_dir)
    report_paths = sorted(reports_dir.glob("lane-*.json"))
    if not report_paths:
        raise SystemExit("no_lane_reports_found")
    reports = [json.loads(path.read_text(encoding="utf-8"))
               for path in report_paths]
    queue = build_consolidated_image_queue(
        reports, require_all_lanes=args.require_all_lanes)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    try:
        temporary.write_text(json.dumps(queue, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps({
        "source_report_count": queue["source_report_count"],
        "queued_stories": queue["queued_stories"],
        "publication_approval": False,
        "publication_triggered": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
