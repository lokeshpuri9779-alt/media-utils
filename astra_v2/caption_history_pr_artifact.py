"""Validate downloaded ASTRA caption-history proposal artifacts before PR creation."""
from __future__ import annotations

import hashlib

from astra_v2.caption_history_pr_proposal import (
    _parse_history,
    _require_caption_additions,
)


def validate_proposal_artifact(
    proposal: dict,
    base_history_bytes: bytes,
    expected_base_sha: str,
    expected_run_id: str,
    expected_branch: str,
) -> bytes:
    """Return validated proposal bytes or fail closed on any identity/content mismatch."""
    if not isinstance(proposal, dict):
        raise ValueError("proposal artifact must be a JSON object")
    if not isinstance(base_history_bytes, bytes):
        raise ValueError("base history must be supplied as bytes")
    if proposal.get("schema") != "astra.caption.history_pr_proposal.v1":
        raise ValueError("unsupported proposal schema")
    if proposal.get("review_only") is not True or proposal.get("published") is not False:
        raise ValueError("proposal must remain review-only and unpublished")
    for field in ("branch_created", "commit_created", "pull_request_created", "publication_authorized"):
        if proposal.get(field) is not False:
            raise ValueError(f"proposal side-effect flag must remain false: {field}")
    if proposal.get("base_commit_sha") != expected_base_sha:
        raise ValueError("proposal base SHA mismatch")
    if str(proposal.get("run_id")) != str(expected_run_id):
        raise ValueError("proposal source run mismatch")
    if proposal.get("changed_path") != "data/story_history.jsonl" or proposal.get("append_only") is not True:
        raise ValueError("proposal is not an append-only history change")

    history = proposal.get("history_jsonl")
    if not isinstance(history, str):
        raise ValueError("proposal history must be text")
    proposed_bytes = history.encode("utf-8")
    proposed_digest = hashlib.sha256(proposed_bytes).hexdigest()
    if proposal.get("proposed_sha256") != proposed_digest:
        raise ValueError("proposal content digest mismatch")
    base_digest = hashlib.sha256(base_history_bytes).hexdigest()
    if proposal.get("base_sha256") != base_digest:
        raise ValueError("proposal base-history digest mismatch")
    if not proposed_bytes.startswith(base_history_bytes):
        raise ValueError("proposal rewrites or reorders existing history")

    try:
        base_text = base_history_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("base history is not valid UTF-8") from exc
    base_rows = _parse_history(base_text, "base history")
    proposed_rows = _parse_history(history, "proposal history")
    if proposed_rows[:len(base_rows)] != base_rows:
        raise ValueError("proposal history is not an unchanged parsed prefix")
    _require_caption_additions(
        proposed_rows[len(base_rows):], "proposal history")

    added_records = proposal.get("added_records")
    base_records = proposal.get("base_records")
    total_records = proposal.get("total_records")
    counts = (added_records, base_records, total_records)
    if any(isinstance(value, bool) or not isinstance(value, int) for value in counts):
        raise ValueError("proposal record counts must be integers")
    actual_additions = len(proposed_rows) - len(base_rows)
    if added_records <= 0 or added_records != actual_additions:
        raise ValueError("proposal added-record count does not match validated JSONL")
    if base_records != len(base_rows) or total_records != len(proposed_rows):
        raise ValueError("proposal base/total record counts do not match validated JSONL")
    if total_records != base_records + added_records:
        raise ValueError("proposal record counts are inconsistent")

    existing = {row["fingerprint"] for row in base_rows}
    additions = [row["fingerprint"] for row in proposed_rows[len(base_rows):]]
    if len(set(additions)) != len(additions) or any(item in existing for item in additions):
        raise ValueError("proposal contains duplicate premise fingerprints")

    expected = f"astra/history-batch-{expected_run_id}-{proposed_digest[:10]}"
    if proposal.get("branch") != expected or expected_branch != expected:
        raise ValueError("proposal branch is not derived from the proposal digest")
    return proposed_bytes
