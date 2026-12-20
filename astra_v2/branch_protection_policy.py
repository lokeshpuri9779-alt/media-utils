"""Fail-closed validation for ASTRA's required GitHub branch policy."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any

def validate_branch_protection(policy: dict[str, Any]) -> None:
    if not isinstance(policy, dict):
        raise ValueError("branch protection response must be an object")
    reviews = policy.get("required_pull_request_reviews")
    checks = policy.get("required_status_checks")
    reviews = reviews if isinstance(reviews, dict) else {}
    checks = checks if isinstance(checks, dict) else {}
    failures: list[str] = []
    count = reviews.get("required_approving_review_count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        failures.append("at least one approving review is not required")
    if reviews.get("dismiss_stale_reviews") is not True:
        failures.append("stale approvals are not dismissed")
    if checks.get("strict") is not True:
        failures.append("required status checks are not strict")
    contexts = set(checks.get("contexts") or [])
    modern_checks = checks.get("checks") or []
    if isinstance(modern_checks, list):
        contexts.update(item.get("context") for item in modern_checks
                        if isinstance(item, dict) and isinstance(item.get("context"), str))
    if "caption-contracts" not in contexts:
        failures.append("caption-contracts is not a required status check")
    if (policy.get("allow_force_pushes") or {}).get("enabled") is not False:
        failures.append("force pushes are not explicitly disabled")
    if (policy.get("allow_deletions") or {}).get("enabled") is not False:
        failures.append("branch deletion is not explicitly disabled")
    if failures:
        raise ValueError("Branch protection gate failed: " + "; ".join(failures))

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("policy_json", type=Path)
    args = parser.parse_args()
    validate_branch_protection(json.loads(args.policy_json.read_text(encoding="utf-8")))
    print("Verified main protection: review, stale-review dismissal, strict caption-contracts, no force pushes, no deletion.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
