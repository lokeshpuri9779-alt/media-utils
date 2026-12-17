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



def build_consolidated_review_packet(packets, require_all_lanes=False):
    """Merge lane review tasks by exact content/scene identity without approval."""
    tasks_by_identity = {}
    seen_lanes = set()
    instructions = None

    for packet in packets:
        if (not isinstance(packet, dict)
                or packet.get("schema_version") != 1
                or packet.get("kind") != "astra_independent_scene_artwork_review_packet"
                or packet.get("automatic_approval") is not False
                or packet.get("automatic_image_generation") is not False
                or packet.get("publication_approval") is not False
                or packet.get("publication_triggered") is not False
                or packet.get("semantic_quality") != "not_verified"
                or packet.get("review_status") != "pending_human_artwork_and_provenance_review"):
            raise ValueError("untrusted_artwork_review_packet")

        lane = packet.get("source_report_lane")
        if type(lane) is not int or not 0 <= lane <= 8:
            raise ValueError("invalid_review_packet_lane")
        if lane in seen_lanes:
            raise ValueError("duplicate_review_packet_lane")
        seen_lanes.add(lane)

        packet_instructions = packet.get("instructions")
        if not isinstance(packet_instructions, str) or not packet_instructions.strip():
            raise ValueError("missing_review_instructions")
        if instructions is None:
            instructions = packet_instructions
        elif instructions != packet_instructions:
            raise ValueError("review_instruction_mismatch")

        tasks = packet.get("tasks")
        if not isinstance(tasks, list) or len(tasks) > 100:
            raise ValueError("invalid_review_tasks")
        for task in tasks:
            if (not isinstance(task, dict)
                    or not isinstance(task.get("content_id"), str)
                    or not task["content_id"].strip()
                    or not isinstance(task.get("scene_id"), str)
                    or not task["scene_id"].strip()
                    or type(task.get("shot")) is not int
                    or task["shot"] < 1
                    or not (
                        task.get("scene_id") == str(task.get("content_id")) + ":shot:" + str(task.get("shot"))
                        or (isinstance(task.get("scene_id"), str)
                            and len(task["scene_id"]) == 3
                            and task["scene_id"].isdigit()
                            and int(task["scene_id"]) == task["shot"])
                    )
                    or task.get("scene_identity_status") != "bound"):
                raise ValueError("unbound_review_task_identity")
            independent_review = task.get("independent_review")
            if (task.get("archive_eligible") is not False
                    or task.get("publication_approval") is not False
                    or not isinstance(independent_review, dict)
                    or independent_review.get("approved") is not False):
                raise ValueError("review_task_claims_approval")
            identity = (task["content_id"], task["scene_id"])
            existing = tasks_by_identity.get(identity)
            if existing is None:
                tasks_by_identity[identity] = {
                    "task": dict(task),
                    "source_lanes": {lane},
                }
            elif existing["task"] != task:
                raise ValueError("cross_lane_review_task_mismatch")
            else:
                existing["source_lanes"].add(lane)

    if require_all_lanes and seen_lanes != set(range(9)):
        raise ValueError("incomplete_review_packet_lane_set")

    merged_tasks = []
    for identity in sorted(tasks_by_identity,
                           key=lambda value: (value[0], tasks_by_identity[value]["task"]["shot"], value[1])):
        entry = tasks_by_identity[identity]
        task = dict(entry["task"])
        task["source_lanes"] = sorted(entry["source_lanes"])
        merged_tasks.append(task)

    return {
        "schema_version": 1,
        "kind": "astra_consolidated_independent_scene_artwork_review_packet",
        "source_lanes": sorted(seen_lanes),
        "task_count": len(merged_tasks),
        "tasks": merged_tasks,
        "instructions": instructions or "",
        "review_status": "pending_human_artwork_and_provenance_review",
        "semantic_quality": "not_verified",
        "automatic_approval": False,
        "automatic_image_generation": False,
        "publication_approval": False,
        "publication_triggered": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reports-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--require-all-lanes", action="store_true")
    parser.add_argument("--review-packets-dir")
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
    summary = {
        "source_report_count": queue["source_report_count"],
        "queued_stories": queue["queued_stories"],
        "publication_approval": False,
        "publication_triggered": False,
    }
    if args.review_packets_dir:
        packet_dir = Path(args.review_packets_dir)
        packet_paths = sorted(packet_dir.glob("lane-*.json"))
        if not packet_paths:
            raise SystemExit("no_lane_review_packets_found")
        packets = [json.loads(path.read_text(encoding="utf-8"))
                   for path in packet_paths]
        review_packet = build_consolidated_review_packet(
            packets, require_all_lanes=args.require_all_lanes)
        if review_packet["source_lanes"] != queue["source_lanes"]:
            raise ValueError("report_review_packet_lane_set_mismatch")
        packet_output = output.with_name("consolidated-artwork-review-packet.json")
        packet_temporary = packet_output.with_suffix(packet_output.suffix + ".tmp")
        try:
            packet_temporary.write_text(
                json.dumps(review_packet, indent=2, sort_keys=True) + "\n",
                encoding="utf-8")
            packet_temporary.replace(packet_output)
        finally:
            packet_temporary.unlink(missing_ok=True)
        summary["review_task_count"] = review_packet["task_count"]
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
