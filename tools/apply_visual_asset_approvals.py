"""Apply explicit, per-asset human review decisions to an ASTRA asset manifest.

This tool never approves assets from integrity checks alone. Each approval must
name one asset, match its current SHA-256, identify the reviewer, include a
timestamp and a meaningful visual-review note. Decisions are capped per run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

MAX_DECISIONS = 50
MIN_NOTE_LENGTH = 20


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid_json:{path}") from exc


def apply_decisions(manifest_path: Path, decisions_path: Path, ledger_path: Path):
    manifest_path = Path(manifest_path)
    decisions_path = Path(decisions_path)
    ledger_path = Path(ledger_path)
    manifest = _load_json(manifest_path)
    decisions_doc = _load_json(decisions_path)
    if not isinstance(manifest, dict) or not isinstance(manifest.get("assets"), list):
        raise ValueError("invalid_asset_manifest")
    decisions = decisions_doc.get("decisions") if isinstance(decisions_doc, dict) else None
    if not isinstance(decisions, list) or not decisions:
        raise ValueError("no_review_decisions")
    if len(decisions) > MAX_DECISIONS:
        raise ValueError("review_batch_limit_exceeded")

    entries = {row.get("id"): row for row in manifest["assets"]
               if isinstance(row, dict) and isinstance(row.get("id"), str)}
    seen = set()
    ledger = _load_json(ledger_path) if ledger_path.exists() else {
        "schema": "astra.visual.asset.review-ledger.v1", "decisions": []}
    if not isinstance(ledger, dict) or not isinstance(ledger.get("decisions"), list):
        raise ValueError("invalid_review_ledger")
    recorded = {row.get("asset_id") for row in ledger["decisions"]
                if isinstance(row, dict)}

    verified = []
    for decision in decisions:
        if not isinstance(decision, dict):
            raise ValueError("invalid_decision")
        asset_id = decision.get("asset_id")
        if not isinstance(asset_id, str) or asset_id in seen:
            raise ValueError("missing_or_duplicate_asset_id")
        seen.add(asset_id)
        entry = entries.get(asset_id)
        if entry is None:
            raise ValueError(f"unknown_asset:{asset_id}")
        if entry.get("status") != "pending_review":
            raise ValueError(f"asset_not_pending_review:{asset_id}")
        expected = entry.get("sha256")
        supplied = decision.get("sha256")
        if not isinstance(expected, str) or supplied != expected:
            raise ValueError(f"asset_hash_mismatch:{asset_id}")
        asset_path = (manifest_path.parent.parent / entry.get("path", "")).resolve()
        root = manifest_path.parent.parent.resolve()
        if not asset_path.is_relative_to(root) or not asset_path.is_file():
            raise ValueError(f"asset_file_missing_or_unsafe:{asset_id}")
        digest = hashlib.sha256(asset_path.read_bytes()).hexdigest()
        if digest != expected:
            raise ValueError(f"asset_file_hash_mismatch:{asset_id}")
        reviewer = decision.get("reviewer")
        reviewed_at = decision.get("reviewed_at")
        note = decision.get("note")
        outcome = decision.get("decision")
        if not isinstance(reviewer, str) or not reviewer.strip():
            raise ValueError("reviewer_required")
        if not isinstance(reviewed_at, str):
            raise ValueError("review_timestamp_required")
        try:
            parsed = datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("invalid_review_timestamp") from exc
        if parsed.tzinfo is None:
            raise ValueError("review_timestamp_must_include_timezone")
        if not isinstance(note, str) or len(note.strip()) < MIN_NOTE_LENGTH:
            raise ValueError("specific_visual_review_note_required")
        if outcome not in ("approve", "reject"):
            raise ValueError("decision_must_be_approve_or_reject")
        if asset_id in recorded:
            raise ValueError(f"asset_already_reviewed:{asset_id}")
        verified.append({
            "asset_id": asset_id, "sha256": expected, "reviewer": reviewer.strip(),
            "reviewed_at": parsed.astimezone(timezone.utc).isoformat(),
            "decision": outcome, "note": note.strip(),
        })

    # Mutate only after every decision and source file has passed validation.
    for row in verified:
        entries[row["asset_id"]]["status"] = (
            "approved" if row["decision"] == "approve" else "rejected")
    ledger["decisions"].extend(verified)
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")
    ledger_path.write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    return {"reviewed": len(verified),
            "approved": sum(row["decision"] == "approve" for row in verified),
            "rejected": sum(row["decision"] == "reject" for row in verified)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("decisions", type=Path)
    parser.add_argument("--ledger", type=Path, default=Path("art/review-ledger.json"))
    args = parser.parse_args()
    result = apply_decisions(args.manifest, args.decisions, args.ledger)
    print("ASTRA_ASSET_REVIEW_RESULT=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
