"""Record explicit human decisions without changing production asset manifests.

The ledger is a separate review record. An approve decision means editorial
human approval only; it never grants render or publication authority.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

DECISIONS = {
    "approve": "human_approved",
    "reject": "human_rejected",
    "hold": "on_hold",
}


def record_decisions(manifest_path, decisions_path, output_path, *, reviewer):
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("reviewer_required")
    manifest_path = Path(manifest_path)
    decisions_path = Path(decisions_path)
    output_path = Path(output_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rows = manifest.get("assets")
    if not isinstance(rows, list):
        raise ValueError("invalid_asset_manifest")
    known = {row.get("id"): row for row in rows
             if isinstance(row, dict) and isinstance(row.get("id"), str)}
    incoming = json.loads(decisions_path.read_text(encoding="utf-8"))
    if isinstance(incoming, dict) and incoming.get("schema") == "astra.cinematic-background-human-review-template.v1":
        incoming = incoming.get("decisions")
    if not isinstance(incoming, list):
        raise ValueError("decisions_must_be_list")
    seen = set()
    records = []
    for item in incoming:
        if not isinstance(item, dict):
            raise ValueError("invalid_decision")
        asset_id = item.get("asset_id")
        if asset_id not in known:
            raise ValueError("unknown_asset_id")
        if asset_id in seen:
            raise ValueError("duplicate_asset_decision")
        seen.add(asset_id)
        asset = known[asset_id]
        if asset.get("status", "pending_review") != "pending_review":
            raise ValueError("asset_not_pending_review")
        if item.get("sha256") != asset.get("sha256"):
            raise ValueError("asset_hash_mismatch")
        decision = item.get("decision")
        if decision not in DECISIONS:
            raise ValueError("invalid_decision_value")
        records.append({
            "asset_id": asset_id,
            "scene": asset.get("scene"),
            "sha256": asset.get("sha256"),
            "decision": decision,
            "review_status": DECISIONS[decision],
            "reviewer": reviewer.strip(),
            "note": str(item.get("note") or "").strip()[:500],
            "production_approval_changed": False,
            "render_authorized": False,
            "publication_authorized": False,
        })
    ledger = {
        "schema": "astra.cinematic-background-human-review.v1",
        "records": records,
        "record_count": len(records),
        "production_manifest_modified": False,
        "production_approval_changed": False,
        "render_authorized": False,
        "publication_authorized": False,
        "human_review_recorded": True,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    return ledger


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--decisions", required=True,
                        help="JSON list of asset_id, sha256 and approve/reject/hold")
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = record_decisions(args.manifest, args.decisions, args.output,
                              reviewer=args.reviewer)
    print(json.dumps({
        "record_count": result["record_count"],
        "production_manifest_modified": False,
        "publication_authorized": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
