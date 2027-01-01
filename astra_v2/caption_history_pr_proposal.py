"""Build a fail-closed, append-only originality-history PR proposal.

This module does not create branches, commits, pull requests, or publish content.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from astra_v2.github_local_story_generator import _fingerprint

# New caption-history records use exactly this schema. The repository history
# file also contains older, already-approved records written by earlier
# pipelines; those exact legacy schemas are accepted when parsing existing
# history so the append-only prefix can be verified without rewriting them.
# Anything else fails closed.
CAPTION_RECORD_KEYS = frozenset({"title", "premise", "fingerprint"})
_LEGACY_RECORD_KEYS = (
    frozenset({
        "content_id", "fingerprint", "premise", "status", "story_text",
        "title", "visual_asset_fingerprints",
    }),
    frozenset({
        "fingerprint", "premise", "story_text", "title",
        "visual_asset_fingerprints",
    }),
    # Parallel-batch fingerprint records also carry their lane and hook
    # pattern; already-approved rows in the repository history use it.
    frozenset({
        "content_id", "fingerprint", "hook_pattern", "lane", "premise",
        "status", "story_text", "title", "visual_asset_fingerprints",
    }),
)
_KNOWN_RECORD_KEYS = (CAPTION_RECORD_KEYS,) + _LEGACY_RECORD_KEYS


def _validate_history_row(row: dict, label: str, number: int) -> None:
    if frozenset(row) not in _KNOWN_RECORD_KEYS:
        raise ValueError(f"{label} line {number} has an unexpected schema")
    if not all(isinstance(row.get(key), str) and row[key].strip()
               for key in ("title", "premise", "fingerprint")):
        raise ValueError(f"{label} line {number} has missing fields")
    for key in ("content_id", "status", "story_text", "hook_pattern", "lane"):
        if key in row and not (isinstance(row[key], str) and row[key].strip()):
            raise ValueError(f"{label} line {number} has missing fields")
    if "visual_asset_fingerprints" in row:
        assets = row["visual_asset_fingerprints"]
        if not isinstance(assets, list) or not all(
                isinstance(item, str) and item.strip() for item in assets):
            raise ValueError(f"{label} line {number} has missing fields")
    if _fingerprint(row["premise"]) != row["fingerprint"]:
        raise ValueError(f"{label} line {number} has an invalid premise fingerprint")


def _parse_history(text: str, label: str) -> list[dict]:
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{label} has invalid JSON on line {number}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"{label} line {number} must be an object")
        _validate_history_row(row, label, number)
        rows.append(row)
    return rows


def _require_caption_additions(additions: list[dict], label: str) -> None:
    """New records must use the caption schema; legacy schemas are read-only."""
    for row in additions:
        if frozenset(row) != CAPTION_RECORD_KEYS:
            raise ValueError(
                f"{label} additions must use the caption record schema")


def build_history_pr_proposal(base_text: str, proposed_text: str,
                              batch_report: dict, run_id: str | int,
                              base_commit_sha: str | None = None) -> dict:
    """Validate a complete batch and return an exact append-only PR proposal."""
    expected_run_id = str(run_id)
    if not expected_run_id.isdigit():
        raise ValueError("run ID must contain only digits")
    if base_commit_sha is not None and (len(base_commit_sha) != 40 or any(c not in "0123456789abcdef" for c in base_commit_sha)):
        raise ValueError("base commit SHA must be a lowercase 40-character Git SHA")
    if not isinstance(batch_report, dict):
        raise ValueError("batch report must be a JSON object")
    if str(batch_report.get("run_id")) != expected_run_id:
        raise ValueError("batch report run ID does not match proposal")
    if batch_report.get("batch_result") != "success" or batch_report.get("batch_complete") is not True:
        raise ValueError("only a complete successful nine-lane batch can propose history")
    if batch_report.get("history_merge_blocked") is not False:
        raise ValueError("batch report marks history merge as blocked")
    required_lanes = {
        "brain_puzzle", "science_explained", "india_gk", "money_business",
        "mystery", "geography_gk", "psychology", "what_if", "trending_topics",
    }
    for field in ("candidate_files_found", "rendered_packages_verified"):
        value = batch_report.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value != 9:
            raise ValueError("batch report must verify exactly nine rendered packages")
    for field in ("required_lanes", "verified_lanes"):
        value = batch_report.get(field)
        if (not isinstance(value, list) or len(value) != 9
                or any(not isinstance(lane, str) for lane in value)
                or len(set(value)) != 9 or set(value) != required_lanes):
            raise ValueError("batch report lane evidence does not match the exact nine-lane contract")
    for field in ("missing_lanes", "unexpected_lanes", "duplicate_lanes", "rejected_packages"):
        if batch_report.get(field):
            raise ValueError(f"batch report contains {field}")
    if batch_report.get("review_only") is not True or batch_report.get("published") is not False:
        raise ValueError("batch report must remain review-only and unpublished")

    base_rows = _parse_history(base_text, "base history")
    proposed_rows = _parse_history(proposed_text, "proposed history")
    if proposed_rows[:len(base_rows)] != base_rows:
        raise ValueError("proposal must preserve the exact base history as an unchanged prefix")
    additions = proposed_rows[len(base_rows):]
    _require_caption_additions(additions, "proposed history")
    if not additions:
        raise ValueError("proposal contains no new history records")
    known = {row["fingerprint"] for row in base_rows}
    added_seen = set()
    for row in additions:
        fingerprint = row["fingerprint"]
        if fingerprint in known or fingerprint in added_seen:
            raise ValueError("proposal contains a duplicate premise fingerprint")
        added_seen.add(fingerprint)
    reported_additions = batch_report.get("new_history_records")
    if (isinstance(reported_additions, bool) or not isinstance(reported_additions, int)
            or reported_additions != len(additions)):
        raise ValueError("batch report new-history count does not match the proposal")

    if base_text and not base_text.endswith("\n"):
        raise ValueError("base history must end at a complete JSONL record")
    # Preserve every existing byte. The aggregator appends json.dumps() rows
    # using its default separators, so validate only the appended suffix against
    # that exact serialization instead of rewriting historical records.
    canonical = base_text + "".join(
        json.dumps(row, ensure_ascii=False) + "\n" for row in additions
    )
    base_digest = hashlib.sha256(base_text.encode("utf-8")).hexdigest()
    proposed_digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if canonical != proposed_text:
        raise ValueError("proposed history must preserve the base bytes and use canonical appended JSONL")
    branch = f"astra/history-batch-{expected_run_id}-{proposed_digest[:10]}"
    return {
        "schema": "astra.caption.history_pr_proposal.v1",
        "run_id": expected_run_id,
        "base_commit_sha": base_commit_sha,
        "branch": branch,
        "base_sha256": base_digest,
        "proposed_sha256": proposed_digest,
        "base_records": len(base_rows),
        "added_records": len(additions),
        "total_records": len(proposed_rows),
        "changed_path": "data/story_history.jsonl",
        "append_only": True,
        "review_only": True,
        "published": False,
        "branch_created": False,
        "commit_created": False,
        "pull_request_created": False,
        "publication_authorized": False,
        "history_jsonl": canonical,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-history", required=True)
    parser.add_argument("--proposed-history", required=True)
    parser.add_argument("--batch-report", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--base-commit-sha")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    report = json.loads(Path(args.batch_report).read_text(encoding="utf-8"))
    proposal = build_history_pr_proposal(
        Path(args.base_history).read_text(encoding="utf-8"),
        Path(args.proposed_history).read_text(encoding="utf-8"),
        report,
        args.run_id,
        args.base_commit_sha,
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(proposal, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    print(json.dumps({key: value for key, value in proposal.items()
                      if key != "history_jsonl"}, indent=2))


if __name__ == "__main__":
    main()
