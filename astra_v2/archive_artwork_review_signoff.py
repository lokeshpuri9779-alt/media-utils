"""Offline Ed25519 signer for one independently inspected archived scene image."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from astra_v2.artwork_review_contract import (
    archive_artwork_request_sha256, canonical, verify_artwork_review,
)


def sign_archive_artwork_review(*, receipt_path, asset_id, image_path,
                                private_key_path, trusted_public_key_path,
                                reviewer_id, decisions_path,
                                confirm_visual_review=False,
                                semantic_match=False, character_continuity=False):
    if confirm_visual_review is not True:
        raise ValueError("explicit_scene_visual_review_confirmation_required")
    if semantic_match is not True or character_continuity is not True:
        raise ValueError("semantic_and_continuity_attestations_required")
    if not isinstance(reviewer_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{3,100}", reviewer_id):
        raise ValueError("invalid_reviewer_identity")
    receipt = json.loads(Path(receipt_path).read_text(encoding="utf-8"))
    if (not isinstance(receipt, dict) or receipt.get("schema") != "astra.artwork.archive.v1"
            or receipt.get("approved") != 0 or not isinstance(receipt.get("assets"), list)):
        raise ValueError("invalid_pending_archive_receipt")
    matches = [row for row in receipt["assets"] if isinstance(row, dict)
               and row.get("id") == asset_id and row.get("status") == "pending_review"]
    if len(matches) != 1:
        raise ValueError("archive_scene_not_found_or_ambiguous")
    row = matches[0]
    if row.get("category") != "background":
        raise ValueError("unsupported_archive_artwork_category")
    artifact = row.get("artifact")
    if not isinstance(artifact, dict):
        raise ValueError("archive_artifact_record_missing")
    digest = artifact.get("sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("archive_artifact_digest_invalid")
    image = Path(image_path)
    if not image.is_file() or hashlib.sha256(image.read_bytes()).hexdigest() != digest:
        raise ValueError("review_image_does_not_match_archive_receipt")
    request_id = archive_artwork_request_sha256(row)
    for field in ("story_content_id", "scene_id"):
        if not isinstance(row.get(field), str) or not row[field].strip():
            raise ValueError("archive_scene_identity_missing")

    secret = Path(private_key_path)
    if not secret.is_file() or not 0 < secret.stat().st_size <= 16384:
        raise ValueError("reviewer_private_key_unavailable")
    if os.name == "posix" and stat.S_IMODE(secret.stat().st_mode) & 0o077:
        raise ValueError("reviewer_private_key_permissions_not_private")
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        private = serialization.load_pem_private_key(secret.read_bytes(), password=None)
        if not isinstance(private, Ed25519PrivateKey):
            raise ValueError("reviewer_key_must_be_ed25519")
        public = Path(trusted_public_key_path).read_text(encoding="ascii").strip()
        raw_public = base64.b64decode(public, validate=True)
        derived = private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        if raw_public != derived:
            raise ValueError("reviewer_key_not_trusted")
    except (OSError, UnicodeError, TypeError, ValueError) as exc:
        raise ValueError("reviewer_key_invalid_or_untrusted") from exc

    record = {
        "schema_version": 1, "request_sha256": request_id,
        "asset_sha256": digest, "story_content_id": row["story_content_id"],
        "scene_id": row["scene_id"], "reviewer_id": reviewer_id,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "decision": "approve", "semantic_match": True,
        "character_continuity": True,
    }
    document = {"record": record,
                "signature_ed25519": base64.b64encode(private.sign(canonical(record))).decode("ascii")}
    verify_artwork_review(document, public_key_b64=public,
        expected={"request_sha256": request_id, "asset_sha256": digest,
                  "story_content_id": row["story_content_id"], "scene_id": row["scene_id"]})

    decisions_file = Path(decisions_path)
    decisions_file.parent.mkdir(parents=True, exist_ok=True)
    decisions = {}
    if decisions_file.exists():
        decisions = json.loads(decisions_file.read_text(encoding="utf-8"))
        if not isinstance(decisions, dict):
            raise ValueError("existing_artwork_decisions_must_be_object")
    if asset_id in decisions:
        raise ValueError("archive_artwork_review_already_exists")
    decisions[asset_id] = document
    temporary = decisions_file.with_name(decisions_file.name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(decisions, sort_keys=True, indent=2) + "\n")
        os.replace(temporary, decisions_file)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return {"status": "authenticated_archive_artwork_review_signed",
            "asset_id": asset_id, "reviewer_id": reviewer_id,
            "signature_verified": True, "production_approved": False,
            "publisher_eligible": False, "published": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", required=True)
    parser.add_argument("--asset-id", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--private-key", required=True)
    parser.add_argument("--trusted-public-key", required=True)
    parser.add_argument("--reviewer-id", required=True)
    parser.add_argument("--decisions", required=True)
    parser.add_argument("--confirm-visual-review", action="store_true")
    parser.add_argument("--semantic-match", action="store_true")
    parser.add_argument("--character-continuity", action="store_true")
    args = parser.parse_args(argv)
    result = sign_archive_artwork_review(
        receipt_path=args.receipt, asset_id=args.asset_id, image_path=args.image,
        private_key_path=args.private_key, trusted_public_key_path=args.trusted_public_key,
        reviewer_id=args.reviewer_id, decisions_path=args.decisions,
        confirm_visual_review=args.confirm_visual_review,
        semantic_match=args.semantic_match, character_continuity=args.character_continuity)
    print("ASTRA_ARCHIVE_ARTWORK_REVIEW_SIGNED=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
