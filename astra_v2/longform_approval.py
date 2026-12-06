"""Fail-closed validation for durable long-form human visual approval receipts."""
from __future__ import annotations

import re


SOURCE_WORKFLOWS = {
    "ASTRA V2 - Preload Approved Videos",
    "ASTRA V2 - Long-form Preload",
}


def validate_longform_approval_receipt(candidate, receipt, source_run, approval_run):
    """Return a rejection reason, or None only for a verified human approval."""
    if not isinstance(candidate, dict) or candidate.get("format") != "long":
        return "not_long_form_candidate"
    content_id = str(candidate.get("content_id") or "")
    render_hash = str(candidate.get("sha256") or "").lower()
    if not content_id or not re.fullmatch(r"[0-9a-f]{64}", render_hash):
        return "candidate_identity_or_hash_invalid"
    if not isinstance(receipt, dict):
        return "approval_receipt_missing"
    if (receipt.get("schema_version") != 1
            or receipt.get("status") != "validated_approval"
            or receipt.get("approved_for_publication") is not True):
        return "approval_receipt_not_validated"
    if receipt.get("content_id") != content_id:
        return "approval_content_id_mismatch"
    if str(receipt.get("render_sha256") or "").lower() != render_hash:
        return "approval_render_hash_mismatch"
    validation = receipt.get("validation")
    if (not isinstance(validation, dict)
            or validation.get("pass") is not True
            or validation.get("status") != "approved"
            or validation.get("content_id") != content_id
            or str(validation.get("render_sha256") or "").lower() != render_hash
            or validation.get("reviewed_scene_count") != validation.get("expected_scene_count")
            or not isinstance(validation.get("expected_scene_count"), int)
            or validation.get("expected_scene_count") < 1):
        return "approval_validation_evidence_invalid"

    source_id = str(receipt.get("source_run_id") or "")
    source_artifact = str(receipt.get("source_artifact_name") or "")
    if not re.fullmatch(r"[0-9]+", source_id):
        return "source_run_id_invalid"
    if not source_artifact.startswith(f"astra-longform-visual-review-{source_id}-"):
        return "source_artifact_not_bound_to_run"
    if (not isinstance(source_run, dict)
            or str(source_run.get("id")) != source_id
            or source_run.get("name") not in SOURCE_WORKFLOWS
            or source_run.get("head_branch") != "main"
            or source_run.get("conclusion") != "success"):
        return "source_preload_run_untrusted"

    approval_id = str(receipt.get("approval_workflow_run_id") or "")
    approver = str(receipt.get("approved_by_github_actor") or "").strip()
    actor = (approval_run or {}).get("actor") if isinstance(approval_run, dict) else None
    if not re.fullmatch(r"[0-9]+", approval_id) or not approver:
        return "approval_workflow_identity_missing"
    if (not isinstance(approval_run, dict)
            or str(approval_run.get("id")) != approval_id
            or approval_run.get("name") != "ASTRA Long-form Review Approval"
            or approval_run.get("event") != "workflow_dispatch"
            or approval_run.get("head_branch") != "main"
            or approval_run.get("conclusion") != "success"
            or not isinstance(actor, dict)
            or str(actor.get("login") or "").casefold() != approver.casefold()):
        return "approval_workflow_run_untrusted"
    return None
