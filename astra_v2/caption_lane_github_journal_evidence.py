"""Read-only gate for merged journal PR review and CI evidence."""
from __future__ import annotations
import re
from typing import Any
from astra_v2.caption_lane_github_journal_merge import verify_merged_journal_pr

_SHA = re.compile(r"[0-9a-f]{40}")


def verify_journal_pr_evidence(
    pull_request: dict[str, Any],
    reviews: list[dict[str, Any]],
    check_runs: list[dict[str, Any]],
    post_merge_journal: dict[str, Any],
    *,
    expected_author_login: str,
    expected_head_repo: str,
    expected_head_sha: str,
    expected_proposed_digest: str,
    observed_base_ref_sha: str,
    required_check_name: str = "caption-contracts",
) -> dict[str, Any]:
    """Require independent approval and a successful check on the exact PR head."""
    if not isinstance(pull_request, dict):
        raise ValueError("journal_pr_snapshot_invalid")
    if not isinstance(expected_author_login, str) or not expected_author_login.strip():
        raise ValueError("journal_pr_expected_author_invalid")
    if not isinstance(expected_head_repo, str) or not expected_head_repo.strip():
        raise ValueError("journal_pr_expected_head_repo_invalid")
    if pull_request.get("author_login") != expected_author_login:
        raise ValueError("journal_pr_author_mismatch")
    if pull_request.get("head_repo_full_name") != expected_head_repo:
        raise ValueError("journal_pr_head_repository_mismatch")
    if not isinstance(reviews, list):
        raise ValueError("journal_pr_reviews_invalid")
    latest_reviews: dict[str, dict[str, Any]] = {}
    for review in reviews:
        if not isinstance(review, dict):
            continue
        reviewer = review.get("user_login")
        submitted_at = review.get("submitted_at")
        if not isinstance(reviewer, str) or not reviewer.strip():
            continue
        if not isinstance(submitted_at, str) or not submitted_at:
            continue
        previous = latest_reviews.get(reviewer.casefold())
        if previous is None or submitted_at > previous["submitted_at"]:
            latest_reviews[reviewer.casefold()] = review
    approvals = []
    for reviewer_key, review in latest_reviews.items():
        reviewer = review.get("user_login")
        if (review.get("state") == "APPROVED"
                and reviewer_key != expected_author_login.casefold()
                and not reviewer_key.endswith("[bot]")
                and review.get("commit_id") == expected_head_sha):
            approvals.append(reviewer)
    if not approvals:
        raise ValueError("journal_pr_independent_current_head_approval_missing")
    if not isinstance(check_runs, list):
        raise ValueError("journal_pr_check_runs_invalid")
    latest_required_check = None
    for run in check_runs:
        if (not isinstance(run, dict) or run.get("name") != required_check_name
                or run.get("head_sha") != expected_head_sha):
            continue
        started_at = run.get("started_at")
        if not isinstance(started_at, str) or not started_at:
            continue
        if (latest_required_check is None
                or started_at > latest_required_check["started_at"]):
            latest_required_check = run
    successful = (latest_required_check is not None
                  and latest_required_check.get("conclusion") == "success")
    if not successful:
        raise ValueError("journal_pr_required_check_not_successful_on_head")
    receipt = verify_merged_journal_pr(
        pull_request, post_merge_journal,
        expected_head_sha=expected_head_sha,
        expected_proposed_digest=expected_proposed_digest,
        observed_base_ref_sha=observed_base_ref_sha,
    )
    receipt.update({
        "schema": "astra.caption.serial_journal_pr_evidence_receipt.v1",
        "approved_reviewers": sorted(set(approvals), key=str.casefold),
        "required_check": required_check_name,
        "required_check_head_sha": expected_head_sha,
        "review_and_ci_evidence_confirmed": True,
        "publication_authorized": False,
        "upload_called": False,
    })
    return receipt
