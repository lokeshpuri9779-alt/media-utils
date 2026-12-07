"""Fail-closed scene eligibility report from technical intake plus human ledger.

This is an audit handoff, not production approval. It never edits asset manifests,
copies assets into production, or authorizes rendering/publication.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

REQUIRED_COUNTS = {"observatory": 2, "city": 1, "underwater": 1}
VALID_REVIEW_STATES = {"human_approved", "human_rejected", "on_hold"}


def _validate_report_integrity(intake, entries):
    candidate_count = intake.get("candidate_count")
    if type(candidate_count) is not int or candidate_count != len(entries):
        raise ValueError("intake_candidate_count_mismatch")
    declared = intake.get("scene_counts")
    if not isinstance(declared, dict):
        raise ValueError("intake_scene_counts_missing")
    scenes = set(declared)
    if any(not isinstance(scene, str) or not scene for scene in scenes):
        raise ValueError("intake_scene_counts_invalid")
    if any(type(count) is not int or count < 0 for count in declared.values()):
        raise ValueError("intake_scene_counts_invalid")
    scenes.update(asset.get("scene") for asset in entries if isinstance(asset, dict))
    actual = {scene: sum(asset.get("scene") == scene for asset in entries)
              for scene in sorted(scenes)}
    if declared != actual:
        raise ValueError("intake_scene_counts_mismatch")


def build_gate(intake_report_path, ledger_path, required_counts=REQUIRED_COUNTS):
    intake = json.loads(Path(intake_report_path).read_text(encoding="utf-8"))
    ledger = json.loads(Path(ledger_path).read_text(encoding="utf-8"))
    if intake.get("schema") != "astra.cinematic-background-intake-report.v1":
        raise ValueError("invalid_intake_report")
    if ledger.get("schema") != "astra.cinematic-background-human-review.v1":
        raise ValueError("invalid_human_review_ledger")
    if (ledger.get("production_manifest_modified") is not False
            or ledger.get("production_approval_changed") is not False
            or ledger.get("render_authorized") is not False
            or ledger.get("publication_authorized") is not False
            or ledger.get("human_review_recorded") is not True):
        raise ValueError("invalid_review_ledger_safety_flags")
    if (intake.get("approval_changed") is not False
            or intake.get("render_authorized") is not False
            or intake.get("publication_authorized") is not False):
        raise ValueError("invalid_intake_safety_flags")
    entries = intake.get("assets")
    records = ledger.get("records")
    if not isinstance(entries, list) or not isinstance(records, list):
        raise ValueError("invalid_asset_or_review_records")
    _validate_report_integrity(intake, entries)
    record_count = ledger.get("record_count")
    if type(record_count) is not int or record_count != len(records):
        raise ValueError("ledger_record_count_mismatch")
    technical = {}
    for asset in entries:
        if not isinstance(asset, dict):
            raise ValueError("invalid_intake_asset")
        key = (asset.get("asset_id"), asset.get("sha256"))
        if not all(key) or key in technical:
            raise ValueError("invalid_or_duplicate_intake_asset")
        if (asset.get("technical_validation") != "passed"
                or asset.get("editorial_status") != "pending_review"):
            raise ValueError("asset_not_pending_technical_intake")
        if (asset.get("approval_changed") is not False
                or asset.get("render_authorized") is not False
                or asset.get("publication_authorized") is not False):
            raise ValueError("invalid_asset_safety_flags")
        technical[key] = asset
    approved = []
    seen = set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("invalid_review_record")
        key = (record.get("asset_id"), record.get("sha256"))
        if not all(key) or key in seen:
            raise ValueError("duplicate_or_invalid_ledger_record")
        seen.add(key)
        asset = technical.get(key)
        if asset is None:
            raise ValueError("ledger_asset_hash_not_in_intake")
        if record.get("scene") != asset.get("scene"):
            raise ValueError("ledger_scene_mismatch")
        if record.get("review_status") not in VALID_REVIEW_STATES:
            raise ValueError("invalid_review_status")
        if not isinstance(record.get("reviewer"), str) or not record["reviewer"].strip():
            raise ValueError("reviewer_missing")
        if (record.get("production_approval_changed") is not False
                or record.get("render_authorized") is not False
                or record.get("publication_authorized") is not False):
            raise ValueError("invalid_review_record_safety_flags")
        if record["review_status"] == "human_approved":
            approved.append({"asset_id": key[0], "sha256": key[1],
                             "scene": asset["scene"], "path": asset["path"],
                             "license": asset["license"]})
    counts = {scene: sum(item["scene"] == scene for item in approved)
              for scene in sorted(set(required_counts) | {x["scene"] for x in approved})}
    missing = {scene: count - counts.get(scene, 0)
               for scene, count in required_counts.items()
               if counts.get(scene, 0) < count}
    return {
        "schema": "astra.cinematic-background-review-gate.v1",
        "approved_asset_count": len(approved),
        "approved_assets": approved,
        "approved_scene_counts": counts,
        "required_scene_counts": dict(required_counts),
        "missing_scene_counts": missing,
        "scene_requirements_met": not missing,
        "audit_eligible": not missing,
        "production_manifest_modified": False,
        "render_authorized": False,
        "publication_authorized": False,
        "manual_render_authorization_required": True,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--intake-report", required=True)
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = build_gate(args.intake_report, args.ledger)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    print(json.dumps({k: result[k] for k in (
        "approved_asset_count", "approved_scene_counts", "missing_scene_counts",
        "audit_eligible", "render_authorized", "publication_authorized")},
        sort_keys=True))


if __name__ == "__main__":
    main()
