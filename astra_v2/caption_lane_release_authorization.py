"""Verify a separate offline authorization for caption-lane queue integration.

The receipt is bound to one immutable preview and expires quickly. Verification
never writes publisher state, changes production flags, enqueues, or publishes.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_production_approval import verify_caption_production_approval

SCHEMA = "astra.caption.lane_release_authorization.v1"
PREVIEW_SCHEMA = "astra.caption.lane_queue_preview.v1"
SCOPE = "caption_lane_queue_integration_only"
MAX_VALIDITY = timedelta(hours=24)


def _read(path, label):
    p = Path(path)
    if p.is_symlink() or not p.is_file() or p.stat().st_size > 2 * 1024 * 1024:
        raise ValueError(label + "_missing_or_invalid")
    try:
        raw = p.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(label + "_invalid") from exc
    if not isinstance(value, dict):
        raise ValueError(label + "_invalid")
    return value, raw


def _instant(value, label):
    if not isinstance(value, str):
        raise ValueError(label + "_invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError) as exc:
        raise ValueError(label + "_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(label + "_timezone_required")
    return parsed.astimezone(timezone.utc)


def verify_caption_lane_release_authorization(
    *, bundle_dir, authorization_path, release_public_key,
    independent_public_key, editorial_public_key, qa_registry_path,
    qa_public_key, production_public_key, now=None,
):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("authorization_now_must_be_timezone_aware")
    now = now.astimezone(timezone.utc)
    root = Path(bundle_dir).resolve()

    production = verify_caption_production_approval(
        bundle_dir=root,
        independent_public_key=independent_public_key,
        editorial_public_key=editorial_public_key,
        qa_registry_path=qa_registry_path,
        qa_public_key=qa_public_key,
        production_public_key=production_public_key,
    )
    if production.get("verified") is not True:
        raise ValueError("caption_production_receipt_not_verified")
    production_qa = production.get("caption_qa")
    if (not isinstance(production_qa, dict)
            or production_qa.get("scene_coverage_complete") is not True
            or type(production_qa.get("scene_count")) is not int
            or production_qa.get("scene_count") < 1):
        raise ValueError("caption_lane_release_scene_coverage_not_verified")

    preview, preview_raw = _read(
        root / "caption-lane-queue-preview.json", "caption_lane_preview")
    if preview.get("schema") != PREVIEW_SCHEMA:
        raise ValueError("caption_lane_preview_schema_invalid")
    if preview.get("candidate_id") != production.get("candidate_id"):
        raise ValueError("caption_lane_release_candidate_mismatch")
    queue_record = preview.get("queue_record_preview")
    if (not isinstance(queue_record, dict)
            or queue_record.get("caption_qa") != production_qa):
        raise ValueError("caption_lane_release_scene_qa_mismatch")
    if preview.get("lane") != "caption_only_nonfiction":
        raise ValueError("caption_lane_preview_lane_invalid")
    if preview.get("release_authorization_required") is not True or preview.get("release_authorized") is not False:
        raise ValueError("caption_lane_preview_authorization_state_invalid")
    if any(preview.get(key) is not False for key in (
        "production_approved", "production_ready", "publisher_eligible",
        "queue_written", "published",
    )):
        raise ValueError("caption_lane_preview_must_remain_non_publishable")

    approval, _ = _read(root / "production-approval.json", "production_approval")
    production_record = approval.get("record")
    if not isinstance(production_record, dict):
        raise ValueError("production_approval_record_invalid")
    prior_reviewers = {
        str(production_record.get(key, "")).strip().casefold()
        for key in ("video_reviewer_id", "editorial_reviewer_id",
                    "av_qa_reviewer_id", "production_reviewer_id")
    }
    if "" in prior_reviewers:
        raise ValueError("production_reviewer_identity_missing")

    document, _ = _read(authorization_path, "caption_lane_release_authorization")
    if set(document) != {"record", "signature_ed25519"}:
        raise ValueError("caption_lane_release_authorization_schema_invalid")
    record = document["record"]
    required = {
        "schema", "decision", "scope", "candidate_id", "preview_sha256",
        "authorized_by", "authorized_at", "expires_at",
    }
    if not isinstance(record, dict) or set(record) != required:
        raise ValueError("caption_lane_release_authorization_record_invalid")
    if (record["schema"] != SCHEMA
            or record["decision"] != "authorize_caption_lane_queue_integration"
            or record["scope"] != SCOPE
            or record["candidate_id"] != preview.get("candidate_id")
            or record["preview_sha256"] != hashlib.sha256(preview_raw).hexdigest()):
        raise ValueError("caption_lane_release_authorization_binding_mismatch")

    signer = record["authorized_by"]
    if not isinstance(signer, str) or not signer.strip() or signer.strip().casefold() in prior_reviewers:
        raise ValueError("caption_lane_authorizer_must_be_independent")
    signed_at = _instant(record["authorized_at"], "caption_lane_authorized_at")
    expires_at = _instant(record["expires_at"], "caption_lane_expires_at")
    if signed_at > now + timedelta(minutes=5):
        raise ValueError("caption_lane_authorization_from_future")
    if expires_at <= now:
        raise ValueError("caption_lane_authorization_expired")
    if expires_at <= signed_at or expires_at - signed_at > MAX_VALIDITY:
        raise ValueError("caption_lane_authorization_validity_invalid")

    try:
        raw_key = base64.b64decode(release_public_key, validate=True)
        signature = base64.b64decode(document["signature_ed25519"], validate=True)
        if len(raw_key) != 32 or len(signature) != 64:
            raise ValueError("caption_lane_authorization_signature_length_invalid")
        Ed25519PublicKey.from_public_bytes(raw_key).verify(signature, _canonical(record))
    except (ValueError, TypeError, InvalidSignature) as exc:
        raise ValueError("caption_lane_authorization_signature_invalid") from exc

    return {
        "status": "caption_lane_queue_integration_authorization_verified",
        "candidate_id": preview["candidate_id"],
        "scene_coverage_complete": True,
        "scene_count": production_qa["scene_count"],
        "authorized_by": signer,
        "expires_at": expires_at.isoformat(),
        "queue_integration_authorized": True,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
        "next_action": "fresh_live_duplicate_quota_spacing_preflight_and_separate_queue_writer_required",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--authorization", required=True)
    parser.add_argument("--release-public-key", required=True)
    parser.add_argument("--independent-public-key", required=True)
    parser.add_argument("--editorial-public-key", required=True)
    parser.add_argument("--qa-registry", required=True)
    parser.add_argument("--qa-public-key", required=True)
    parser.add_argument("--production-public-key", required=True)
    args = parser.parse_args(argv)
    result = verify_caption_lane_release_authorization(
        bundle_dir=args.bundle,
        authorization_path=args.authorization,
        release_public_key=Path(args.release_public_key).read_text(encoding="ascii").strip(),
        independent_public_key=Path(args.independent_public_key).read_text(encoding="ascii").strip(),
        editorial_public_key=Path(args.editorial_public_key).read_text(encoding="ascii").strip(),
        qa_registry_path=args.qa_registry,
        qa_public_key=Path(args.qa_public_key).read_text(encoding="ascii").strip(),
        production_public_key=Path(args.production_public_key).read_text(encoding="ascii").strip(),
    )
    print("ASTRA_CAPTION_LANE_RELEASE_AUTHORIZATION=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
