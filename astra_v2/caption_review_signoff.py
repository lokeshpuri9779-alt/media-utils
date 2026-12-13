"""Offline signing tool for independently reviewed caption-only Shorts.

The reviewer must hold the Ed25519 private key outside producer workflows.
Signing attests to a complete human review of the exact MP4 and caption sidecar;
it does not grant production approval or trigger publication.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import json
import hashlib
import os
from pathlib import Path
import re
import stat

from astra_v2.caption_handoff_contract import (
    _canonical, _json, _sha256, verify_review_bundle,
)


def sign_caption_review(*, bundle_dir, private_key_path, trusted_public_key_path,
                        reviewer_id, output_path=None, confirm_full_video=False):
    """Create a non-overwriting Ed25519 receipt after explicit full-video review."""
    if confirm_full_video is not True:
        raise ValueError("explicit_full_video_review_confirmation_required")
    if not isinstance(reviewer_id, str) or not re.fullmatch(
            r"[A-Za-z0-9_.-]{3,100}", reviewer_id):
        raise ValueError("invalid_reviewer_identity")

    root = Path(bundle_dir)
    candidate = _json(root / "candidate.json")
    review = _json(root / "rayvan-short.review.json")
    captions_path = root / "rayvan-short.captions.json"
    video_path = root / "rayvan-short.mp4"
    captions = _json(captions_path)
    for flag in ("approved", "production_ready", "published"):
        if candidate.get(flag) is not False or review.get(flag) is not False:
            raise ValueError("review bundle must remain unpublished and unapproved")
    candidate_id = candidate.get("content_id") or candidate.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        raise ValueError("candidate_identity_missing")
    if review.get("candidate_id") != candidate_id:
        raise ValueError("candidate_identity_mismatch")
    render = review.get("render")
    if (not isinstance(render, dict) or render.get("quality_check") != "passed"
            or render.get("published") is not False
            or render.get("resolution") != "1080x1920"):
        raise ValueError("render_review_not_eligible")
    if not video_path.is_file() or video_path.stat().st_size < 1024:
        raise ValueError("review_mp4_missing_or_too_small")
    if not isinstance(captions.get("captions"), list) or not captions["captions"]:
        raise ValueError("caption_sidecar_missing_or_empty")

    output = Path(output_path) if output_path else root / "review-decision.json"
    expected_output = root / "review-decision.json"
    if output.resolve() != expected_output.resolve():
        raise ValueError("review_output_must_be_inside_bundle")
    if output.exists():
        raise ValueError("review_output_already_exists")

    secret = Path(private_key_path)
    if not secret.is_file() or not 0 < secret.stat().st_size <= 16384:
        raise ValueError("reviewer_private_key_unavailable")
    if os.name == "posix" and stat.S_IMODE(secret.stat().st_mode) & 0o077:
        raise ValueError("reviewer_private_key_permissions_not_private")

    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        loaded = serialization.load_pem_private_key(secret.read_bytes(), password=None)
        if not isinstance(loaded, Ed25519PrivateKey):
            raise ValueError("reviewer_key_must_be_ed25519")
        public_key = Path(trusted_public_key_path).read_text(encoding="ascii").strip()
        trusted_raw = base64.b64decode(public_key, validate=True)
        derived_raw = loaded.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        if trusted_raw != derived_raw:
            raise ValueError("reviewer_key_not_trusted")
    except (OSError, UnicodeError, TypeError, ValueError) as exc:
        raise ValueError("reviewer_key_invalid_or_untrusted") from exc

    record = {
        "schema_version": 1,
        "candidate_id": candidate_id,
        "candidate_sha256": hashlib.sha256(
            _canonical(candidate)).hexdigest(),
        "video_sha256": _sha256(video_path),
        "captions_sha256": _sha256(captions_path),
        "reviewer_id": reviewer_id,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "decision": "approve",
        "complete_video_reviewed": True,
    }
    signed = {
        "record": record,
        "signature_ed25519": base64.b64encode(
            loaded.sign(_canonical(record))).decode("ascii"),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(signed, sort_keys=True, indent=2) + "\n")
        verified = verify_review_bundle(root, public_key)
        if verified.get("status") != "authenticated_review_verified_not_production_approved":
            raise ValueError("caption_review_signature_validation_failed")
    except BaseException:
        output.unlink(missing_ok=True)
        raise

    return {
        "status": "authenticated_caption_review_signed",
        "candidate_id": candidate_id,
        "reviewer_id": reviewer_id,
        "signature_verified": True,
        "eligible_for_production_review": True,
        "production_approved": False,
        "publisher_eligible": False,
        "published": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--private-key", required=True)
    parser.add_argument("--trusted-public-key", required=True)
    parser.add_argument("--reviewer-id", required=True)
    parser.add_argument("--output")
    parser.add_argument("--confirm-full-video-reviewed", action="store_true")
    args = parser.parse_args(argv)
    result = sign_caption_review(
        bundle_dir=args.bundle, private_key_path=args.private_key,
        trusted_public_key_path=args.trusted_public_key,
        reviewer_id=args.reviewer_id, output_path=args.output,
        confirm_full_video=args.confirm_full_video_reviewed,
    )
    print("ASTRA_CAPTION_REVIEW_SIGNED=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
