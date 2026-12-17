"""Convert trusted scene-gap reports into bounded image-preproduction intake.

This adapter only queues original story context. It never generates, approves,
or publishes artwork; provider configuration and human review remain separate.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def build_image_queue(report):
    if (not isinstance(report, dict)
            or report.get("schema_version") != 2
            or report.get("report_type") != "fiction_scene_artwork_repair_queue"
            or report.get("publication_approval") is not False
            or report.get("automatic_image_generation") is not False
            or report.get("semantic_quality") != "not_verified"):
        raise ValueError("untrusted_artwork_gap_report")
    items = report.get("items")
    if not isinstance(items, list) or len(items) > 24:
        raise ValueError("invalid_artwork_gap_items")

    rewrites = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("invalid_artwork_gap_item")
        content_id = item.get("content_id")
        context = item.get("story_context")
        if not isinstance(content_id, str) or not content_id.strip() or not isinstance(context, dict):
            continue
        if context.get("content_id") != content_id:
            raise ValueError("story_identity_mismatch")
        beats = context.get("story_beats")
        gaps = item.get("missing_shots")
        if not isinstance(beats, list) or not beats or len(beats) > 24:
            continue
        if not isinstance(gaps, list) or not gaps:
            continue
        if content_id in seen:
            raise ValueError("duplicate_story_identity")
        seen.add(content_id)

        # Keep the original complete beat sequence so illustration_requests
        # retains exact zero-padded scene IDs and continuity context.
        if any(not isinstance(beat, dict) or not isinstance(beat.get("speech"), str)
               or not beat["speech"].strip() for beat in beats):
            continue
        gap_scene_ids = []
        for row in gaps:
            if not isinstance(row, dict):
                continue
            scene_id = row.get("scene_id")
            shot = row.get("shot")
            if (type(shot) is int and 1 <= shot <= len(beats)
                    and isinstance(scene_id, str) and len(scene_id) == 3
                    and scene_id.isdigit() and int(scene_id) == shot):
                gap_scene_ids.append(scene_id)
            elif (type(shot) is int and 1 <= shot <= len(beats)
                  and scene_id == f"{content_id}:shot:{shot}"):
                # The trusted gap reporter uses content_id:shot:N. Bind it
                # to the same zero-padded beat ID only when both identity and
                # one-based ordinal match the original story context.
                gap_scene_ids.append(f"{shot:03d}")
        # Never ask an image provider to guess which narration beat a gap
        # refers to. If the source report cannot prove exact scene identity,
        # leave the item in its original human-review packet only.
        gap_scene_ids = list(dict.fromkeys(gap_scene_ids))
        if not gap_scene_ids:
            continue
        rewrites.append({
            "status": "awaiting_independent_editorial_approval",
            "story": dict(context),
            "gap_scene_ids": gap_scene_ids,
        })
    return {
        "schema_version": 1,
        "kind": "astra_review_only_image_preproduction_queue",
        "source_lane": report.get("lane"),
        "rewrites": rewrites,
        "queued_stories": len(rewrites),
        "automatic_generation": False,
        "automatic_approval": False,
        "publication_approval": False,
        "publication_triggered": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    queue = build_image_queue(report)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    try:
        temporary.write_text(json.dumps(queue, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps({"queued_stories": queue["queued_stories"],
                      "publication_approval": False,
                      "publication_triggered": False}, sort_keys=True))


if __name__ == "__main__":
    main()
