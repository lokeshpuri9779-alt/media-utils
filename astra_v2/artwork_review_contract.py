"""Ed25519 contract for independent, scene-bound AI artwork review receipts."""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
from datetime import datetime
from pathlib import Path

_RECORD_KEYS = frozenset({
    "schema_version", "request_sha256", "asset_sha256",
    "story_content_id", "scene_id", "reviewer_id", "reviewed_at",
    "decision", "semantic_match", "character_continuity",
})


def canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def verify_artwork_review(document: dict, *, public_key_b64: str,
                          expected: dict | None = None) -> dict:
    """Verify an independently signed decision and optionally bind expected scene evidence."""
    if not isinstance(document, dict) or set(document) != {"record", "signature_ed25519"}:
        raise ValueError("artwork review document schema is invalid")
    record, signature = document.get("record"), document.get("signature_ed25519")
    if not isinstance(record, dict) or set(record) != _RECORD_KEYS:
        raise ValueError("artwork review record schema is invalid")
    if type(record.get("schema_version")) is not int or record["schema_version"] != 1:
        raise ValueError("artwork review schema version is invalid")
    if (record.get("decision") != "approve"
            or record.get("semantic_match") is not True
            or record.get("character_continuity") is not True):
        raise ValueError("independent visual review is incomplete")
    for key in ("request_sha256", "asset_sha256"):
        value = record.get(key)
        if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise ValueError("artwork review digest is invalid")
    for key in ("story_content_id", "scene_id", "reviewer_id"):
        value = record.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > 200:
            raise ValueError("artwork review identity is invalid")
    reviewed_at = record.get("reviewed_at")
    if not isinstance(reviewed_at, str):
        raise ValueError("artwork review timestamp is missing")
    try:
        parsed = datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("timezone required")
    except (ValueError, OverflowError) as exc:
        raise ValueError("artwork review timestamp is invalid") from exc
    if expected:
        for key in ("request_sha256", "asset_sha256", "story_content_id", "scene_id"):
            if record.get(key) != expected.get(key):
                raise ValueError("signed artwork review does not match exact scene asset")
    class _InvalidSignature(Exception):
        pass
    InvalidSignature = _InvalidSignature
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        raw_key = base64.b64decode(public_key_b64, validate=True)
        raw_signature = base64.b64decode(signature, validate=True)
        if len(raw_key) != 32 or len(raw_signature) != 64:
            raise ValueError("invalid Ed25519 key or signature length")
        Ed25519PublicKey.from_public_bytes(raw_key).verify(raw_signature, canonical(record))
    except (ValueError, TypeError, binascii.Error, InvalidSignature) as exc:
        raise ValueError("independent artwork reviewer signature is invalid") from exc
    except ImportError as exc:
        raise ValueError("cryptography dependency is unavailable") from exc
    return record


def signed_document_sha256(document: dict) -> str:
    return hashlib.sha256(canonical(document)).hexdigest()


def trusted_public_key(value: str | None = None) -> str:
    import os
    key = value if value is not None else os.getenv("ASTRA_ART_REVIEW_PUBLIC_KEY", "")
    if not isinstance(key, str) or not key.strip():
        raise ValueError("trusted independent artwork reviewer public key is missing")
    return key.strip()


def archive_artwork_request_sha256(row: dict) -> str:
    """Bind a review to one immutable archive row, including its remote artifact locator."""
    if not isinstance(row, dict) or not isinstance(row.get("artifact"), dict):
        raise ValueError("invalid_archive_artwork_row")
    artifact = row["artifact"]
    payload = {
        "asset_id": row.get("id"),
        "archive_status": row.get("status"),
        "source_status": row.get("source_status"),
        "category": row.get("category"),
        "story_content_id": row.get("story_content_id"),
        "scene_id": row.get("scene_id"),
        "artifact_sha256": artifact.get("sha256"),
        "artifact_uri": artifact.get("uri"),
    }
    if payload["archive_status"] != "pending_review":
        raise ValueError("archive_artwork_not_pending_review")
    if not all(isinstance(payload[key], str) and payload[key].strip()
               for key in ("asset_id", "source_status", "category", "story_content_id",
                           "scene_id", "artifact_sha256", "artifact_uri")):
        raise ValueError("archive_artwork_identity_missing")
    return hashlib.sha256(canonical(payload)).hexdigest()
