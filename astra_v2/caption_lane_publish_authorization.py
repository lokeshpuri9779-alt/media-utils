"""Verify a single-use, short-lived authorization for one caption-only upload.

This is the final human authorization boundary. It verifies every upstream
receipt again, but does not upload, enqueue, dispatch, or mutate publisher state.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import uuid

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_lane_platform_preflight import verify_caption_lane_platform_preflight
from astra_v2.caption_lane_release_authorization import verify_caption_lane_release_authorization

SCHEMA = "astra.caption.lane_publish_authorization.v1"
QUEUE_WRITE_SCHEMA = "astra.caption.lane_queue_write_preview.v1"
SCOPE = "caption_lane_single_video_publication"
MAX_VALIDITY = timedelta(minutes=15)
MAX_AGE = timedelta(minutes=2)


def _read(path, label, limit=2 * 1024 * 1024):
    p = Path(path)
    if p.is_symlink() or not p.is_file() or p.stat().st_size > limit:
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


def verify_caption_lane_publish_authorization(
    *, bundle_dir, authorization_path, publish_public_key,
    queue_authorization_path, release_public_key, independent_public_key,
    editorial_public_key, qa_registry_path, qa_public_key,
    production_public_key, platform_receipt_path, platform_public_key,
    expected_channel_id, require_serial_jit_gate=False, now=None,
):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("publish_authorization_now_must_be_timezone_aware")
    now = now.astimezone(timezone.utc)
    if not isinstance(expected_channel_id, str) or not re.fullmatch(
        r"UC[A-Za-z0-9_-]{22}", expected_channel_id
    ):
        raise ValueError("expected_youtube_channel_id_invalid")

    root = Path(bundle_dir).resolve()
    release = verify_caption_lane_release_authorization(
        bundle_dir=root, authorization_path=queue_authorization_path,
        release_public_key=release_public_key,
        independent_public_key=independent_public_key,
        editorial_public_key=editorial_public_key,
        qa_registry_path=qa_registry_path, qa_public_key=qa_public_key,
        production_public_key=production_public_key, now=now,
    )
    if release.get("status") != "caption_lane_queue_integration_authorization_verified":
        raise ValueError("queue_integration_authorization_not_verified")
    if (release.get("scene_coverage_complete") is not True
            or type(release.get("scene_count")) is not int
            or release.get("scene_count") < 1):
        raise ValueError("caption_lane_publish_scene_coverage_not_verified")

    platform = verify_caption_lane_platform_preflight(
        bundle_dir=root, receipt_path=platform_receipt_path,
        trusted_public_key=platform_public_key,
        expected_channel_id=expected_channel_id, now=now,
    )
    if platform.get("status") != "caption_lane_platform_preflight_verified_read_only":
        raise ValueError("platform_preflight_not_verified")

    preview, preview_raw = _read(
        root / "caption-lane-queue-write-preview.json", "caption_lane_queue_write_preview")
    if preview.get("schema") != QUEUE_WRITE_SCHEMA:
        raise ValueError("caption_lane_queue_write_preview_schema_invalid")
    candidate_id = preview.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id:
        raise ValueError("caption_lane_candidate_id_invalid")
    if preview.get("channel_id") != expected_channel_id or platform.get("channel_id") != expected_channel_id:
        raise ValueError("caption_lane_channel_binding_mismatch")
    if release.get("candidate_id") != candidate_id or platform.get("candidate_id") != candidate_id:
        raise ValueError("caption_lane_candidate_binding_mismatch")
    if preview.get("requires_separate_live_queue_activation") is not True:
        raise ValueError("caption_lane_queue_preview_activation_flag_missing")
    if any(preview.get(key) is not False for key in (
        "production_approved", "production_ready", "publisher_eligible",
        "queue_written", "published",
    )):
        raise ValueError("caption_lane_preview_must_remain_non_publishable")

    evidence = preview.get("evidence")
    record = preview.get("queue_record")
    if not isinstance(evidence, dict) or not isinstance(record, dict):
        raise ValueError("caption_lane_publish_evidence_missing")
    for field in ("candidate_sha256", "video_sha256", "captions_sha256"):
        digest = evidence.get(field)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("caption_lane_publish_digest_invalid:" + field)
        if platform.get(field) != digest:
            raise ValueError("caption_lane_platform_media_digest_mismatch:" + field)
    if record.get("content_id") != candidate_id or record.get("renderer") != "caption_only":
        raise ValueError("caption_lane_publish_record_invalid")
    caption_qa = record.get("caption_qa")
    if (not isinstance(caption_qa, dict)
            or caption_qa.get("scene_coverage_complete") is not True
            or type(caption_qa.get("scene_count")) is not int
            or caption_qa.get("scene_count") != release.get("scene_count")):
        raise ValueError("caption_lane_publish_scene_qa_mismatch")
    if evidence.get("platform_preflight_status") != platform.get("status"):
        raise ValueError("caption_lane_platform_evidence_status_mismatch")
    if evidence.get("platform_evidence_expires_at") != platform.get("evidence_expires_at"):
        raise ValueError("caption_lane_platform_evidence_expiry_mismatch")

    release_doc, _ = _read(queue_authorization_path, "queue_authorization")
    release_record = release_doc.get("record") or {}
    production_doc, _ = _read(root / "production-approval.json", "production_approval")
    production_record = production_doc.get("record") or {}
    prior = {
        str(release_record.get("authorized_by", "")).strip().casefold(),
        *(
            str(production_record.get(key, "")).strip().casefold()
            for key in ("video_reviewer_id", "editorial_reviewer_id",
                        "av_qa_reviewer_id", "production_reviewer_id")
        ),
    }
    if "" in prior:
        raise ValueError("caption_lane_prior_reviewer_identity_missing")

    document, _ = _read(authorization_path, "caption_lane_publish_authorization")
    if set(document) != {"record", "signature_ed25519"}:
        raise ValueError("caption_lane_publish_authorization_schema_invalid")
    auth = document["record"]
    required = {
        "schema", "decision", "scope", "attempt_id", "candidate_id", "channel_id",
        "queue_write_preview_sha256", "candidate_sha256", "video_sha256",
        "captions_sha256", "made_for_kids", "authorized_by", "authorized_at", "expires_at",
    }
    optional = {"serial_jit_gate_sha256"}
    if (not isinstance(auth, dict) or not required.issubset(auth)
            or set(auth) - required - optional):
        raise ValueError("caption_lane_publish_authorization_record_invalid")
    auth_jit_digest = auth.get("serial_jit_gate_sha256")
    platform_jit_digest = platform.get("serial_jit_gate_sha256")
    if auth_jit_digest is not None and not re.fullmatch(r"[0-9a-f]{64}", str(auth_jit_digest)):
        raise ValueError("caption_lane_publish_authorization_serial_jit_digest_invalid")
    if require_serial_jit_gate and (
            not isinstance(platform_jit_digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", platform_jit_digest)
            or auth_jit_digest != platform_jit_digest):
        raise ValueError("caption_lane_publish_authorization_serial_jit_binding_required")
    if platform_jit_digest is not None and auth_jit_digest != platform_jit_digest:
        raise ValueError("caption_lane_publish_authorization_serial_jit_binding_mismatch")
    if auth_jit_digest is not None and auth_jit_digest != platform_jit_digest:
        raise ValueError("caption_lane_publish_authorization_serial_jit_binding_mismatch")
    if (
        auth.get("schema") != SCHEMA
        or auth.get("decision") != "authorize_one_public_caption_upload"
        or auth.get("scope") != SCOPE
        or auth.get("candidate_id") != candidate_id
        or auth.get("channel_id") != expected_channel_id
        or auth.get("queue_write_preview_sha256") != hashlib.sha256(preview_raw).hexdigest()
    ):
        raise ValueError("caption_lane_publish_authorization_binding_mismatch")
    if not isinstance(auth.get("attempt_id"), str) or not re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}",
        auth["attempt_id"],
    ):
        raise ValueError("caption_lane_publish_attempt_id_invalid")
    for field in ("candidate_sha256", "video_sha256", "captions_sha256"):
        if auth.get(field) != evidence.get(field):
            raise ValueError("caption_lane_publish_authorization_media_binding_mismatch:" + field)
    if type(auth.get("made_for_kids")) is not bool:
        raise ValueError("caption_lane_publish_audience_classification_required")

    signer = auth.get("authorized_by")
    if not isinstance(signer, str) or not signer.strip() or signer.strip().casefold() in prior:
        raise ValueError("caption_lane_publish_authorizer_must_be_independent")
    signed_at = _instant(auth.get("authorized_at"), "caption_lane_publish_authorized_at")
    expires_at = _instant(auth.get("expires_at"), "caption_lane_publish_expires_at")
    if signed_at > now + timedelta(seconds=5) or now - signed_at > MAX_AGE:
        raise ValueError("caption_lane_publish_authorization_stale_or_future")
    if expires_at <= now or expires_at <= signed_at or expires_at - signed_at > MAX_VALIDITY:
        raise ValueError("caption_lane_publish_authorization_expired_or_overlong")

    try:
        raw_key = base64.b64decode(publish_public_key, validate=True)
        signature = base64.b64decode(document["signature_ed25519"], validate=True)
        if len(raw_key) != 32 or len(signature) != 64:
            raise ValueError("caption_lane_publish_signature_length_invalid")
        Ed25519PublicKey.from_public_bytes(raw_key).verify(signature, _canonical(auth))
    except (ValueError, TypeError, InvalidSignature) as exc:
        raise ValueError("caption_lane_publish_authorization_signature_invalid") from exc

    return {
        "status": "caption_lane_single_upload_authorization_verified",
        "attempt_id": auth["attempt_id"],
        "candidate_id": candidate_id,
        "scene_coverage_complete": True,
        "scene_count": caption_qa["scene_count"],
        "channel_id": expected_channel_id,
        "authorized_by": signer,
        "made_for_kids": auth["made_for_kids"],
        "expires_at": expires_at.isoformat(),
        "serial_jit_gate_sha256": auth_jit_digest,
        "one_public_upload_authorized": True,
        "automatic_retry_authorized": False,
        "queue_written": False,
        "published": False,
        "next_action": "perform_one_channel_locked_upload_only_after_fresh_final_preflight",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--authorization", required=True)
    parser.add_argument("--publish-public-key", required=True)
    parser.add_argument("--queue-authorization", required=True)
    parser.add_argument("--release-public-key", required=True)
    parser.add_argument("--independent-public-key", required=True)
    parser.add_argument("--editorial-public-key", required=True)
    parser.add_argument("--qa-registry", required=True)
    parser.add_argument("--qa-public-key", required=True)
    parser.add_argument("--production-public-key", required=True)
    parser.add_argument("--platform-receipt", required=True)
    parser.add_argument("--platform-public-key", required=True)
    parser.add_argument("--expected-channel-id", required=True)
    args = parser.parse_args(argv)
    key = lambda path: Path(path).read_text(encoding="ascii").strip()
    result = verify_caption_lane_publish_authorization(
        bundle_dir=args.bundle, authorization_path=args.authorization,
        publish_public_key=key(args.publish_public_key),
        queue_authorization_path=args.queue_authorization,
        release_public_key=key(args.release_public_key),
        independent_public_key=key(args.independent_public_key),
        editorial_public_key=key(args.editorial_public_key),
        qa_registry_path=args.qa_registry, qa_public_key=key(args.qa_public_key),
        production_public_key=key(args.production_public_key),
        platform_receipt_path=args.platform_receipt,
        platform_public_key=key(args.platform_public_key),
        expected_channel_id=args.expected_channel_id,
    )
    print("ASTRA_CAPTION_LANE_PUBLISH_AUTHORIZATION=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
