"""Pure post-merge journal readback verifier; performs no GitHub I/O."""
from __future__ import annotations
import re
from typing import Any
from astra_v2.caption_lane_serial_journal import validate_serial_journal
from astra_v2.caption_lane_serial_handoff import canonical_journal_digest

_SHA = re.compile(r"[0-9a-f]{40}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_BRANCH = re.compile(r"astra-journal-proposal/[0-9a-f]{12}-[0-9a-f]{16}")


def verify_merged_journal_pr(
    pull_request: dict[str, Any],
    post_merge_journal: dict[str, Any],
    *,
    expected_base_branch: str = "astra-caption-journal",
    expected_head_sha: str,
    expected_proposed_digest: str,
    observed_base_ref_sha: str,
) -> dict[str, Any]:
    """Accept only a merged PR whose base now contains the exact proposal."""
    if not isinstance(pull_request, dict):
        raise ValueError("journal_pr_snapshot_invalid")
    if pull_request.get("state") != "closed" or pull_request.get("merged") is not True:
        raise ValueError("journal_pr_not_merged")
    if pull_request.get("base") != expected_base_branch:
        raise ValueError("journal_pr_base_branch_invalid")
    head = pull_request.get("head")
    if not isinstance(head, str) or not _BRANCH.fullmatch(head):
        raise ValueError("journal_pr_head_branch_invalid")
    if not isinstance(expected_head_sha, str) or not _SHA.fullmatch(expected_head_sha):
        raise ValueError("journal_pr_expected_head_sha_invalid")
    if pull_request.get("head_sha") != expected_head_sha:
        raise ValueError("journal_pr_head_sha_mismatch")
    merge_sha = pull_request.get("merge_commit_sha")
    if not isinstance(merge_sha, str) or not _SHA.fullmatch(merge_sha):
        raise ValueError("journal_pr_merge_commit_invalid")
    if not isinstance(observed_base_ref_sha, str) or not _SHA.fullmatch(observed_base_ref_sha):
        raise ValueError("journal_pr_observed_base_sha_invalid")
    if not isinstance(expected_proposed_digest, str) or not _DIGEST.fullmatch(expected_proposed_digest):
        raise ValueError("journal_pr_expected_digest_invalid")

    report = validate_serial_journal(post_merge_journal)
    actual_digest = canonical_journal_digest(post_merge_journal)
    if actual_digest != expected_proposed_digest:
        raise ValueError("journal_pr_post_merge_digest_mismatch")
    return {
        "schema": "astra.caption.serial_journal_pr_merge_receipt.v1",
        "base_branch": expected_base_branch,
        "observed_base_ref_sha": observed_base_ref_sha,
        "merge_commit_sha": merge_sha,
        "head_sha": expected_head_sha,
        "journal_digest": actual_digest,
        "event_count": report["event_count"],
        "completed_lanes": report["completed_lanes"],
        "merge_confirmed": True,
        "publication_authorized": False,
        "upload_called": False,
    }
