"""Offline Ed25519 signer for independently inspected ASTRA scene artwork."""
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

from astra_v2.artwork_review_contract import canonical, trusted_public_key, verify_artwork_review


def sign_artwork_review(*, preproduction_path, root, request_sha256,
                        private_key_path, trusted_public_key_path, reviewer_id,
                        output_path, confirm_visual_review=False,
                        semantic_match=False, character_continuity=False):
    """Sign one exact scene only after explicit reviewer attestations."""
    if confirm_visual_review is not True:
        raise ValueError("explicit_scene_visual_review_confirmation_required")
    if semantic_match is not True or character_continuity is not True:
        raise ValueError("semantic_and_continuity_attestations_required")
    if not isinstance(reviewer_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{3,100}", reviewer_id):
        raise ValueError("invalid_reviewer_identity")
    if not isinstance(request_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", request_sha256):
        raise ValueError("invalid_request_digest")
    packet = json.loads(Path(preproduction_path).read_text(encoding="utf-8"))
    rows = packet.get("assets") if isinstance(packet, dict) else None
    matches = [row for row in rows or [] if isinstance(row, dict)
               and row.get("request_sha256") == request_sha256
               and row.get("status") in ("review_only", "cached_review_only")]
    if len(matches) != 1:
        raise ValueError("review_scene_not_found_or_ambiguous")
    row = matches[0]
    base = Path(root).resolve()
    image = (base / row["path"]).resolve()
    if base not in image.parents or not image.is_file():
        raise ValueError("review_image_path_invalid")
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    if digest != row.get("sha256"):
        raise ValueError("review_image_digest_mismatch")
    for key in ("story_content_id", "scene_id"):
        if not isinstance(row.get(key), str) or not row[key].strip():
            raise ValueError("review_scene_identity_missing")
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
        derived = private.public_key().public_bytes(serialization.Encoding.Raw,
                                                    serialization.PublicFormat.Raw)
        if raw_public != derived:
            raise ValueError("reviewer_key_not_trusted")
    except (OSError, UnicodeError, TypeError, ValueError) as exc:
        raise ValueError("reviewer_key_invalid_or_untrusted") from exc
    record = {
        "schema_version": 1, "request_sha256": request_sha256,
        "asset_sha256": digest, "story_content_id": row["story_content_id"],
        "scene_id": row["scene_id"], "reviewer_id": reviewer_id,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "decision": "approve", "semantic_match": True,
        "character_continuity": True,
    }
    document = {"record": record,
                "signature_ed25519": base64.b64encode(private.sign(canonical(record))).decode("ascii")}
    verify_artwork_review(document, public_key_b64=public,
                          expected={key: record[key] for key in (
                              "request_sha256", "asset_sha256", "story_content_id", "scene_id")})
    output = Path(output_path)
    if output.exists():
        raise ValueError("review_receipt_already_exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(document, sort_keys=True, indent=2) + "\n")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {"status": "authenticated_artwork_review_signed", "request_sha256": request_sha256,
            "reviewer_id": reviewer_id, "signature_verified": True,
            "production_approved": False, "publisher_eligible": False, "published": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preproduction", required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--request-sha256", required=True)
    parser.add_argument("--private-key", required=True)
    parser.add_argument("--trusted-public-key", required=True)
    parser.add_argument("--reviewer-id", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-visual-review", action="store_true")
    parser.add_argument("--semantic-match", action="store_true")
    parser.add_argument("--character-continuity", action="store_true")
    args = parser.parse_args(argv)
    result = sign_artwork_review(
        preproduction_path=args.preproduction, root=args.root,
        request_sha256=args.request_sha256, private_key_path=args.private_key,
        trusted_public_key_path=args.trusted_public_key, reviewer_id=args.reviewer_id,
        output_path=args.output, confirm_visual_review=args.confirm_visual_review,
        semantic_match=args.semantic_match, character_continuity=args.character_continuity)
    print("ASTRA_ARTWORK_REVIEW_SIGNED=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
