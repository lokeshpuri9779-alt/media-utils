"""Offline final human signer for one caption-lane public upload authorization.

This tool does not query YouTube, create platform evidence, write queue state,
dispatch workflows, or upload. It only signs after verifying the existing
release authorization and a fresh, independently signed platform receipt.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import uuid

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from astra_v2.caption_handoff_contract import _canonical
from astra_v2.caption_lane_platform_preflight import (
    _instant, _read_json, verify_caption_lane_platform_preflight,
)
from astra_v2.caption_lane_publish_authorization import (
    MAX_VALIDITY, QUEUE_WRITE_SCHEMA, SCHEMA, SCOPE,
    verify_caption_lane_publish_authorization,
)
from astra_v2.caption_lane_release_authorization import (
    verify_caption_lane_release_authorization,
)


def _load_signing_key(private_key_path, trusted_public_key_path):
    secret = Path(private_key_path)
    if (secret.is_symlink() or not secret.is_file()
            or not 0 < secret.stat().st_size <= 16384):
        raise ValueError("publish_private_key_missing_or_invalid")
    if os.name == "posix" and stat.S_IMODE(secret.stat().st_mode) & 0o077:
        raise ValueError("publish_private_key_permissions_not_private")
    try:
        private = serialization.load_pem_private_key(
            secret.read_bytes(), password=None)
        trusted = base64.b64decode(
            Path(trusted_public_key_path).read_text(encoding="ascii").strip(),
            validate=True,
        )
    except (OSError, UnicodeError, TypeError, ValueError) as exc:
        raise ValueError("publish_signing_key_invalid") from exc
    if not isinstance(private, Ed25519PrivateKey):
        raise ValueError("publish_key_must_be_ed25519")
    derived = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    if len(trusted) != 32 or trusted != derived:
        raise ValueError("publish_private_key_not_trusted")
    return private, base64.b64encode(trusted).decode("ascii")


def sign_caption_lane_publish_authorization(
    *, bundle_dir, output_path, queue_authorization_path,
    release_public_key, independent_public_key, editorial_public_key,
    qa_registry_path, qa_public_key, production_public_key,
    platform_receipt_path, platform_public_key, expected_channel_id,
    publish_private_key_path, publish_public_key_path, authorized_by,
    made_for_kids, require_serial_jit_gate=False, now=None,
):
    """Create a non-overwriting, short-lived authorization for exactly one upload."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("publish_authorization_now_must_be_timezone_aware")
    now = now.astimezone(timezone.utc)
    if not isinstance(authorized_by, str) or not re.fullmatch(
            r"[A-Za-z0-9_.-]{3,100}", authorized_by):
        raise ValueError("invalid_publish_authorizer_identity")
    if type(made_for_kids) is not bool:
        raise ValueError("explicit_made_for_kids_classification_required")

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
    platform = verify_caption_lane_platform_preflight(
        bundle_dir=root, receipt_path=platform_receipt_path,
        trusted_public_key=platform_public_key,
        expected_channel_id=expected_channel_id, now=now,
    )
    if platform.get("status") != "caption_lane_platform_preflight_verified_read_only":
        raise ValueError("platform_preflight_not_verified_read_only")
    serial_jit_digest = platform.get("serial_jit_gate_sha256")
    if require_serial_jit_gate and (
            not isinstance(serial_jit_digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", serial_jit_digest)):
        raise ValueError("serial_jit_platform_receipt_binding_required")

    preview_path = root / "caption-lane-queue-write-preview.json"
    preview, preview_raw = _read_json(preview_path, "caption_lane_queue_write_preview")
    if preview.get("schema") != QUEUE_WRITE_SCHEMA:
        raise ValueError("caption_lane_queue_write_preview_schema_invalid")
    evidence = preview.get("evidence")
    if not isinstance(evidence, dict):
        raise ValueError("caption_lane_publish_evidence_missing")
    candidate_id = preview.get("candidate_id")
    if (not isinstance(candidate_id, str) or not candidate_id
            or candidate_id != release.get("candidate_id")
            or candidate_id != platform.get("candidate_id")):
        raise ValueError("caption_lane_candidate_binding_mismatch")
    if preview.get("channel_id") != expected_channel_id:
        raise ValueError("caption_lane_channel_binding_mismatch")
    for field in ("candidate_sha256", "video_sha256", "captions_sha256"):
        if evidence.get(field) != platform.get(field):
            raise ValueError("caption_lane_platform_media_digest_mismatch:" + field)

    queue_doc, _ = _read_json(
        queue_authorization_path, "queue_authorization")
    release_record = queue_doc.get("record") or {}
    production_doc, _ = _read_json(
        root / "production-approval.json", "production_approval")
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
    if authorized_by.strip().casefold() in prior:
        raise ValueError("caption_lane_publish_authorizer_must_be_independent")

    private, trusted_public = _load_signing_key(
        publish_private_key_path, publish_public_key_path)
    platform_expiry = _instant(
        platform.get("evidence_expires_at"), "platform_preflight_expires_at")
    expires = min(now + MAX_VALIDITY, platform_expiry)
    if expires <= now:
        raise ValueError("fresh_platform_evidence_expires_before_authorization")

    record = {
        "schema": SCHEMA,
        "decision": "authorize_one_public_caption_upload",
        "scope": SCOPE,
        "attempt_id": str(uuid.uuid4()),
        "candidate_id": candidate_id,
        "channel_id": expected_channel_id,
        "queue_write_preview_sha256": hashlib.sha256(preview_raw).hexdigest(),
        "candidate_sha256": evidence["candidate_sha256"],
        "video_sha256": evidence["video_sha256"],
        "captions_sha256": evidence["captions_sha256"],
        **({"serial_jit_gate_sha256": serial_jit_digest} if require_serial_jit_gate else {}),
        "made_for_kids": made_for_kids,
        "authorized_by": authorized_by,
        "authorized_at": now.isoformat(),
        "expires_at": expires.isoformat(),
    }
    document = {
        "record": record,
        "signature_ed25519": base64.b64encode(
            private.sign(_canonical(record))).decode("ascii"),
    }

    output = Path(output_path)
    if output.is_symlink() or output.exists():
        raise ValueError("publish_authorization_output_already_exists")
    try:
        output.resolve().relative_to(root)
    except ValueError:
        pass
    else:
        raise ValueError("publish_authorization_output_must_be_outside_sealed_bundle")
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(document, sort_keys=True, indent=2) + "\n")
        verified = verify_caption_lane_publish_authorization(
            bundle_dir=root, authorization_path=output,
            publish_public_key=trusted_public,
            queue_authorization_path=queue_authorization_path,
            release_public_key=release_public_key,
            independent_public_key=independent_public_key,
            editorial_public_key=editorial_public_key,
            qa_registry_path=qa_registry_path, qa_public_key=qa_public_key,
            production_public_key=production_public_key,
            platform_receipt_path=platform_receipt_path,
            platform_public_key=platform_public_key,
            expected_channel_id=expected_channel_id, now=now,
        )
        if verified.get("status") != "caption_lane_single_upload_authorization_verified":
            raise ValueError("signed_publish_authorization_self_verification_failed")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {
        "status": "caption_lane_single_upload_authorization_signed_and_verified",
        "attempt_id": record["attempt_id"],
        "candidate_id": candidate_id,
        "authorized_by": authorized_by,
        "expires_at": expires.isoformat(),
        "signature_verified": True,
        "one_public_upload_authorized": True,
        "automatic_retry_authorized": False,
        "queue_written": False,
        "published": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "bundle", "output", "queue-authorization", "release-public-key",
        "independent-public-key", "editorial-public-key", "qa-registry",
        "qa-public-key", "production-public-key", "platform-receipt",
        "platform-public-key", "expected-channel-id", "publish-private-key",
        "publish-public-key", "authorized-by",
    ):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--made-for-kids", choices=("yes", "no"), required=True)
    parser.add_argument("--require-serial-jit-gate", action="store_true")
    args = parser.parse_args(argv)
    key = lambda path: Path(path).read_text(encoding="ascii").strip()
    result = sign_caption_lane_publish_authorization(
        bundle_dir=args.bundle, output_path=args.output,
        queue_authorization_path=args.queue_authorization,
        release_public_key=key(args.release_public_key),
        independent_public_key=key(args.independent_public_key),
        editorial_public_key=key(args.editorial_public_key),
        qa_registry_path=args.qa_registry, qa_public_key=key(args.qa_public_key),
        production_public_key=key(args.production_public_key),
        platform_receipt_path=args.platform_receipt,
        platform_public_key=key(args.platform_public_key),
        expected_channel_id=args.expected_channel_id,
        publish_private_key_path=args.publish_private_key,
        publish_public_key_path=args.publish_public_key,
        authorized_by=args.authorized_by,
        made_for_kids=args.made_for_kids == "yes",
        require_serial_jit_gate=args.require_serial_jit_gate,
    )
    print("ASTRA_CAPTION_LANE_PUBLISH_SIGNED=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
