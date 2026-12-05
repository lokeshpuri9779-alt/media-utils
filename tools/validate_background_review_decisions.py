"""Validate returned human decisions for a hash-bound ASTRA background review packet.

This records review decisions only. It never edits art/manifest.json, approves
assets for production, or grants story/publication approval.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import zipfile


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ASSET_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
MAX_PACKET_ENTRIES = 64
MAX_SHORTLIST_BYTES = 2 * 1024 * 1024
MAX_ASSET_BYTES = 25 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_BYTES = 256 * 1024 * 1024


def _archive_info(archive: zipfile.ZipFile) -> dict:
    infos = archive.infolist()
    if len(infos) > MAX_PACKET_ENTRIES:
        raise ValueError("review_packet_entry_limit_exceeded")
    names = [info.filename for info in infos]
    if len(names) != len(set(names)):
        raise ValueError("duplicate_review_packet_entry")
    if sum(info.file_size for info in infos) > MAX_TOTAL_UNCOMPRESSED_BYTES:
        raise ValueError("review_packet_uncompressed_size_limit_exceeded")
    return {info.filename: info for info in infos}


def _load_packet(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        infos = _archive_info(archive)
        shortlist_info = infos.get("review-shortlist.json")
        if shortlist_info is None:
            raise ValueError("review_shortlist_missing")
        if shortlist_info.file_size > MAX_SHORTLIST_BYTES:
            raise ValueError("review_shortlist_size_limit_exceeded")
        shortlist = json.loads(archive.read("review-shortlist.json"))
    if (not isinstance(shortlist, dict)
            or shortlist.get("schema") != "astra.visual.asset.review-shortlist.v1"
            or shortlist.get("status") != "pending_independent_human_review"
            or shortlist.get("production_approved") is not False
            or shortlist.get("publication_approved") is not False
            or not isinstance(shortlist.get("assets"), list)
            or not shortlist.get("assets")
            or not isinstance(shortlist.get("asset_count"), int)
            or isinstance(shortlist.get("asset_count"), bool)
            or shortlist.get("asset_count") != len(shortlist.get("assets", []))):
        raise ValueError("invalid_review_shortlist")
    return shortlist


def _verify_packet_assets(packet_path: Path, shortlist: dict) -> None:
    with zipfile.ZipFile(packet_path) as archive:
        infos = _archive_info(archive)
        for asset in shortlist["assets"]:
            if not isinstance(asset, dict):
                raise ValueError("invalid_shortlist_asset")
            asset_id = asset.get("id")
            if not isinstance(asset_id, str) or not ASSET_ID_PATTERN.fullmatch(asset_id):
                raise ValueError("invalid_or_duplicate_shortlist_asset")
            expected_path = f"assets/{asset_id}.png"
            if asset.get("package_file") != expected_path:
                raise ValueError("invalid_review_packet_asset_path")
            info = infos.get(expected_path)
            if info is None:
                raise ValueError(f"review_packet_asset_missing:{asset_id}")
            if info.file_size > MAX_ASSET_BYTES:
                raise ValueError(f"review_packet_asset_size_limit_exceeded:{asset_id}")
            try:
                image_bytes = archive.read(expected_path)
            except KeyError as exc:
                raise ValueError(f"review_packet_asset_missing:{asset_id}") from exc
            if not image_bytes.startswith(PNG_SIGNATURE):
                raise ValueError(f"review_packet_asset_not_png:{asset_id}")
            actual_digest = hashlib.sha256(image_bytes).hexdigest()
            if actual_digest != asset.get("sha256"):
                raise ValueError(f"review_packet_asset_hash_mismatch:{asset_id}")


def validate_decisions(packet_path: Path, decisions_path: Path) -> dict:
    packet_path = Path(packet_path)
    shortlist = _load_packet(packet_path)
    _verify_packet_assets(packet_path, shortlist)
    decisions_doc = json.loads(Path(decisions_path).read_text(encoding="utf-8"))
    if (not isinstance(decisions_doc, dict)
            or decisions_doc.get("schema") != "astra.visual.asset.review-decisions.v1"
            or not isinstance(decisions_doc.get("decisions"), list)):
        raise ValueError("invalid_review_decisions_schema")

    expected = {}
    for asset in shortlist["assets"]:
        if not isinstance(asset, dict):
            raise ValueError("invalid_shortlist_asset")
        asset_id, digest = asset.get("id"), asset.get("sha256")
        if (not isinstance(asset_id, str) or not ASSET_ID_PATTERN.fullmatch(asset_id)
                or asset_id in expected
                or not isinstance(digest, str) or len(digest) != 64
                or any(c not in "0123456789abcdef" for c in digest)
                or asset.get("status") != "pending_review"):
            raise ValueError("invalid_or_duplicate_shortlist_asset")
        expected[asset_id] = digest

    supplied = {}
    for row in decisions_doc["decisions"]:
        if not isinstance(row, dict):
            raise ValueError("invalid_decision_row")
        asset_id, digest = row.get("asset_id"), row.get("sha256")
        if not isinstance(asset_id, str) or asset_id not in expected:
            raise ValueError("unknown_review_asset")
        if asset_id in supplied:
            raise ValueError("duplicate_review_decision")
        if digest != expected[asset_id]:
            raise ValueError("review_decision_hash_mismatch")
        if row.get("decision") not in ("approve", "reject"):
            raise ValueError("invalid_human_review_decision")
        reviewer = row.get("reviewer")
        if not isinstance(reviewer, str) or not reviewer.strip():
            raise ValueError("reviewer_required")
        timestamp = row.get("reviewed_at")
        if not isinstance(timestamp, str):
            raise ValueError("timezone_aware_review_timestamp_required")
        try:
            parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("invalid_review_timestamp") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("timezone_aware_review_timestamp_required")
        note = row.get("review_note")
        if not isinstance(note, str) or len(note.strip()) < 20:
            raise ValueError("specific_review_note_required")
        supplied[asset_id] = {
            "asset_id": asset_id, "sha256": digest,
            "decision": row["decision"], "reviewer": reviewer.strip(),
            "reviewed_at": timestamp, "review_note": note.strip(),
        }

    missing = sorted(set(expected) - set(supplied))
    if missing:
        raise ValueError("incomplete_review_decisions:" + ",".join(missing))

    approved = sum(row["decision"] == "approve" for row in supplied.values())
    rejected = len(supplied) - approved
    return {
        "schema": "astra.visual.asset.review-receipt.v1",
        "packet_asset_count": len(expected),
        "decisions_recorded": len(supplied),
        "approved_for_visual_review": approved,
        "rejected": rejected,
        "human_visual_decisions_validated": True,
        "production_approval": False,
        "publication_approval": False,
        "manifest_modified": False,
        "assets": [supplied[key] for key in sorted(supplied)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    receipt = validate_decisions(args.packet, args.decisions)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    print(json.dumps({key: value for key, value in receipt.items() if key != "assets"},
                     sort_keys=True))


if __name__ == "__main__":
    main()
