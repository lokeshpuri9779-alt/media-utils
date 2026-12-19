"""Validate one shared durable-state snapshot across nine signed lane bundles.

This module is structural only. It does not create or verify signatures,
approve publication, mutate state, or call YouTube.
"""
from __future__ import annotations

import re
from typing import Any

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
COMMIT = re.compile(r"[0-9a-f]{40}")


def validate_shared_state_snapshot(
    snapshots: dict[str, Any], *, current_state_commit: str
) -> dict:
    if not isinstance(current_state_commit, str) or not COMMIT.fullmatch(current_state_commit):
        raise ValueError("caption_nine_lane_current_state_commit_invalid")
    if not isinstance(snapshots, dict) or set(snapshots) != set(LANES):
        raise ValueError("caption_nine_lane_snapshot_lane_set_invalid")

    verified = {}
    for lane in LANES:
        report = snapshots[lane]
        if not isinstance(report, dict):
            raise ValueError(f"caption_nine_lane_snapshot_{lane}_invalid")
        snapshot = report.get("snapshot")
        commit = snapshot.get("source_commit") if isinstance(snapshot, dict) else None
        if not isinstance(commit, str) or not COMMIT.fullmatch(commit):
            raise ValueError(f"caption_nine_lane_snapshot_{lane}_commit_invalid")
        if commit != current_state_commit:
            raise ValueError(f"caption_nine_lane_snapshot_{lane}_stale")
        verified[lane] = commit

    if len(set(verified.values())) != 1:
        raise ValueError("caption_nine_lane_snapshots_not_from_one_state")
    return {
        "schema": "astra.caption.nine_lane_state_snapshot.v1",
        "current_state_commit": current_state_commit,
        "lane_snapshots": verified,
        "verified_count": len(verified),
    }
