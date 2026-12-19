"""Strict manifest validation for a future serial nine-lane publisher.

The validator is deliberately side-effect free: it never uploads, signs,
approves, or dispatches workflows. Source-run authenticity and signed bundle
verification remain responsibilities of the release/publisher workflow.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SCHEMA = "astra.caption.nine_lane_manifest.v1"
LANES = (
    "brain_puzzle",
    "science_explained",
    "india_gk",
    "money_business",
    "mystery",
    "geography_gk",
    "psychology",
    "what_if",
    "trending_topics",
)
RUN_ID = re.compile(r"[1-9][0-9]{0,19}")
ARTIFACT = re.compile(r"astra-caption-release-bundle-([1-9][0-9]{0,19})")


def validate_manifest(value: Any) -> dict:
    if not isinstance(value, dict) or value.get("schema") != SCHEMA:
        raise ValueError("caption_nine_lane_manifest_schema_invalid")
    if value.get("execution_mode") != "dry_run":
        raise ValueError("caption_nine_lane_manifest_must_default_to_dry_run")
    entries = value.get("entries")
    if not isinstance(entries, list) or len(entries) != len(LANES):
        raise ValueError("caption_nine_lane_manifest_must_contain_exactly_nine_entries")

    seen_lanes: set[str] = set()
    seen_runs: set[str] = set()
    normalized = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(f"caption_nine_lane_manifest_entry_{index}_invalid")
        lane = entry.get("lane")
        run_id = entry.get("source_run_id")
        artifact = entry.get("artifact_name")
        if lane not in LANES or lane in seen_lanes:
            raise ValueError(f"caption_nine_lane_manifest_entry_{index}_lane_invalid_or_duplicate")
        if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id) or run_id in seen_runs:
            raise ValueError(f"caption_nine_lane_manifest_entry_{index}_run_id_invalid_or_duplicate")
        match = ARTIFACT.fullmatch(artifact) if isinstance(artifact, str) else None
        if not match or match.group(1) != run_id:
            raise ValueError(f"caption_nine_lane_manifest_entry_{index}_artifact_identity_mismatch")
        seen_lanes.add(lane)
        seen_runs.add(run_id)
        normalized.append({
            "lane": lane,
            "source_run_id": run_id,
            "artifact_name": artifact,
        })

    if seen_lanes != set(LANES):
        raise ValueError("caption_nine_lane_manifest_lane_set_incomplete")
    return {
        "schema": SCHEMA,
        "execution_mode": "dry_run",
        "entries": normalized,
        "entry_count": len(normalized),
    }


def load_manifest(path: str | Path) -> dict:
    source = Path(path)
    if source.is_symlink() or not source.is_file() or source.stat().st_size > 64 * 1024:
        raise ValueError("caption_nine_lane_manifest_file_invalid")
    try:
        value = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("caption_nine_lane_manifest_json_invalid") from exc
    return validate_manifest(value)
