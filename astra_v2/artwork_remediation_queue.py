"""Classify artwork review tasks into human remediation lanes.

This module only organizes existing review tasks. It never generates assets,
changes authored story content, approves artwork, or publishes content.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


REMEDIATION = {
    "signal_graphic_does_not_depict_narrated_event": {
        "category": "scene_specific_signal_artwork",
        "priority": 1,
        "instruction": (
            "Replace the generic signal/icon with reviewed artwork that depicts "
            "the exact narrated event. An abstract symbol alone is insufficient."
        ),
        "preserve": [
            "exact narrated event",
            "authored setting and direction",
            "story and adjacent-scene continuity",
        ],
        "reject_if": [
            "generic icon only",
            "visual depicts a different event",
            "unsupported details are invented",
            "license or provenance is missing",
        ],
    },
    "human_actor_not_supported_by_directed_icons": {
        "category": "character_led_artwork",
        "priority": 1,
        "instruction": (
            "Use reviewed character illustration or licensed human/character "
            "artwork. Match an established cast/design reference when supplied."
        ),
        "preserve": [
            "known cast identity",
            "authored pose/action where specified",
            "established character design and continuity",
        ],
        "reject_if": [
            "human action represented only by a generic icon",
            "cast identity or established design changes",
            "appearance is invented contrary to do_not_infer constraints",
            "rights are unclear",
        ],
    },
    "subject_icon_cannot_depict_narrated_interaction": {
        "category": "multi_subject_interaction_artwork",
        "priority": 1,
        "instruction": (
            "Use one composed scene showing the authored subjects and their "
            "interaction together. The interaction must be visually legible."
        ),
        "preserve": [
            "all authored subjects",
            "their narrated relationship and action direction",
            "the exact interaction described in the story beat",
        ],
        "reject_if": [
            "only one subject is shown",
            "subjects are disconnected or interaction is ambiguous",
            "visual contradicts narration",
            "unsupported participants or props are added",
        ],
    },
}


def classify_artwork_review_task(task):
    """Return a remediation wrapper while preserving the source task verbatim."""
    if not isinstance(task, dict):
        raise ValueError("invalid_artwork_task")
    issue = task.get("renderer_issue") or ""
    rule = next(
        (value for key, value in REMEDIATION.items() if key in issue),
        None,
    )
    if rule is None:
        rule = {
            "category": "standard_scene_artwork_review",
            "priority": 2,
            "instruction": (
                "Review the submitted artwork against the exact authored scene, "
                "cast references, continuity, and asset rights."
            ),
            "preserve": [
                "unmodified authored story beat",
                "known cast and adjacent-scene continuity",
                "documented asset license and provenance",
            ],
            "reject_if": [
                "semantic match is not demonstrated",
                "character or prop continuity fails",
                "asset rights or provenance are missing",
            ],
        }
    return {
        "content_id": task.get("content_id"),
        "scene_id": task.get("scene_id"),
        "shot": task.get("shot"),
        "source_lanes": list(task.get("source_lanes", [])),
        "remediation_category": rule["category"],
        "priority": rule["priority"],
        "human_instruction": rule["instruction"],
        "must_preserve": list(rule["preserve"]),
        "reject_if": list(rule["reject_if"]),
        "source_task": dict(task),
        "automatic_generation": False,
        "automatic_approval": False,
        "publication_approval": False,
        "publication_triggered": False,
    }


def build_artwork_remediation_queue(packet):
    """Validate a consolidated review packet and produce deterministic lanes."""
    if (
        not isinstance(packet, dict)
        or packet.get("schema_version") != 1
        or packet.get("kind")
        != "astra_consolidated_independent_scene_artwork_review_packet"
        or packet.get("review_status")
        != "pending_human_artwork_and_provenance_review"
        or packet.get("semantic_quality") != "not_verified"
        or packet.get("automatic_approval") is not False
        or packet.get("automatic_image_generation") is not False
        or packet.get("publication_approval") is not False
        or packet.get("publication_triggered") is not False
    ):
        raise ValueError("untrusted_consolidated_review_packet")

    tasks = packet.get("tasks")
    if not isinstance(tasks, list) or packet.get("task_count") != len(tasks):
        raise ValueError("invalid_consolidated_review_tasks")

    seen = set()
    lanes = []
    for task in tasks:
        identity = (task.get("content_id"), task.get("scene_id")) if isinstance(task, dict) else None
        if (
            not isinstance(task, dict)
            or not isinstance(task.get("content_id"), str)
            or not task["content_id"].strip()
            or not isinstance(task.get("scene_id"), str)
            or not task["scene_id"].strip()
            or type(task.get("shot")) is not int
            or task["shot"] < 1
            or task.get("scene_identity_status") != "bound"
            or task.get("scene_id") != f'{task.get("content_id")}:shot:{task.get("shot")}'
            or task.get("archive_eligible") is not False
            or task.get("publication_approval") is not False
            or not isinstance(task.get("independent_review"), dict)
            or task["independent_review"].get("approved") is not False
        ):
            raise ValueError("unsafe_or_unbound_artwork_task")
        if identity in seen:
            raise ValueError("duplicate_artwork_task_identity")
        seen.add(identity)
        lanes.append(classify_artwork_review_task(task))

    lanes.sort(key=lambda item: (
        item["priority"], item["remediation_category"],
        item["content_id"], item["shot"], item["scene_id"],
    ))
    counts = {}
    for item in lanes:
        category = item["remediation_category"]
        counts[category] = counts.get(category, 0) + 1

    return {
        "schema_version": 1,
        "kind": "astra_human_artwork_remediation_queue",
        "source_packet_kind": packet["kind"],
        "source_lanes": list(packet.get("source_lanes", [])),
        "task_count": len(lanes),
        "category_counts": dict(sorted(counts.items())),
        "tasks": lanes,
        "review_status": "pending_human_artwork_and_provenance_review",
        "semantic_quality": "not_verified",
        "automatic_generation": False,
        "automatic_approval": False,
        "publication_approval": False,
        "publication_triggered": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    packet = json.loads(Path(args.input).read_text(encoding="utf-8"))
    queue = build_artwork_remediation_queue(packet)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    try:
        temporary.write_text(
            json.dumps(queue, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps({
        "task_count": queue["task_count"],
        "category_counts": queue["category_counts"],
        "automatic_generation": False,
        "automatic_approval": False,
        "publication_approval": False,
        "publication_triggered": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
