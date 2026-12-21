"""Test-only Ed25519 reviewer fixtures; never used by production workflows."""
import base64
from datetime import datetime, timezone

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from astra_v2.artwork_review_contract import canonical


def reviewer_keypair():
    private = Ed25519PrivateKey.generate()
    public = base64.b64encode(private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode("ascii")
    return private, public


def signed_review(asset, private, *, semantic_match=True, character_continuity=True):
    record = {
        "schema_version": 1,
        "request_sha256": asset["request_sha256"],
        "asset_sha256": asset["sha256"],
        "story_content_id": asset["story_content_id"],
        "scene_id": asset["scene_id"],
        "reviewer_id": "fixture-reviewer",
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "decision": "approve",
        "semantic_match": semantic_match,
        "character_continuity": character_continuity,
    }
    return {"record": record,
            "signature_ed25519": base64.b64encode(private.sign(canonical(record))).decode("ascii")}


def signed_archive_review(row, private, *, semantic_match=True, character_continuity=True):
    from astra_v2.artwork_review_contract import archive_artwork_request_sha256
    artifact = row["artifact"]
    record = {
        "schema_version": 1,
        "request_sha256": archive_artwork_request_sha256(row),
        "asset_sha256": artifact["sha256"],
        "story_content_id": row["story_content_id"],
        "scene_id": row["scene_id"],
        "reviewer_id": "fixture-reviewer",
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "decision": "approve",
        "semantic_match": semantic_match,
        "character_continuity": character_continuity,
    }
    return {"record": record,
            "signature_ed25519": base64.b64encode(private.sign(canonical(record))).decode("ascii")}
