"""Validate independent, reviewed audiovisual QA attestations.

The QA registry must be obtained from a trusted, access-controlled review
source, not from the archived package or the producer's own metadata.
This verifier never generates or approves an attestation.
"""
from __future__ import annotations
import hashlib
import base64
import json
import re
from pathlib import Path


def _digest(value):
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("invalid_qa_digest")
    return value


def qa_evidence_digest(record):
    raw = json.dumps(record, sort_keys=True, ensure_ascii=False,
                     separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def verify_qa_claim(claim, candidate, video, registry_path, trusted_public_key_b64=None):
    """Bind a reviewed verdict to the claimed approval and exact MP4 bytes."""
    if not isinstance(claim, dict) or not isinstance(candidate, dict):
        raise ValueError("invalid_qa_claim")
    path = Path(registry_path)
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("trusted_qa_registry_missing_or_invalid")
    if trusted_public_key_b64 is not None:
        registry = verify_signed_qa_registry(path, trusted_public_key_b64)
    else:
        registry = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(registry, dict) or registry.get("schema") != "astra.qa.registry.v1":
            raise ValueError("invalid_qa_registry_schema")
    entries = registry.get("reviews")
    if not isinstance(entries, list) or len(entries) > 10000:
        raise ValueError("invalid_qa_reviews")
    cid = claim.get("content_id")
    matching = [r for r in entries if isinstance(r, dict) and r.get("content_id") == cid]
    if len(matching) != 1:
        raise ValueError("qa_review_missing_or_ambiguous")
    review = matching[0]
    if (review.get("schema") != "astra.av.qa.v1"
            or review.get("decision") != "approve"
            or not isinstance(review.get("reviewer"), str)
            or not review["reviewer"].strip()
            or not isinstance(review.get("review_notes"), str)
            or not review["review_notes"].strip()):
        raise ValueError("qa_review_not_approved")
    if candidate.get("content_id") != cid or candidate.get("format") != "short":
        raise ValueError("qa_candidate_identity_mismatch")
    from astra_v2.adaptive_artifact_store import ArtifactStore
    video_digest = ArtifactStore.digest(Path(video))
    if (review.get("video_sha256") != _digest(video_digest)
            or candidate.get("sha256") != video_digest
            or review.get("approval_digest") != _digest(claim.get("approval_digest"))):
        raise ValueError("qa_evidence_package_mismatch")
    if qa_evidence_digest(review) != _digest(claim.get("qa_digest")):
        raise ValueError("qa_attestation_digest_mismatch")
    from astra_v2.creative import inspect_video
    inspect_video(Path(video), "short")
    return True


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def verify_signed_qa_registry(path, trusted_public_key_b64):
    """Authenticate the complete QA registry envelope using an out-of-band key."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    target = Path(path)
    if (not target.is_file() or target.is_symlink()
            or target.stat().st_size > 4 * 1024 * 1024):
        raise ValueError("trusted_qa_registry_missing_or_invalid")
    try:
        envelope = json.loads(target.read_text(encoding="utf-8"))
        if (not isinstance(envelope, dict)
                or set(envelope) != {"schema", "record", "signature_ed25519"}
                or envelope.get("schema") != "astra.qa.registry.signed.v1"):
            raise ValueError("signed_qa_registry_envelope_invalid")
        record = envelope["record"]
        if (not isinstance(record, dict)
                or set(record) != {"schema", "reviews"}
                or record.get("schema") != "astra.qa.registry.v1"
                or not isinstance(record.get("reviews"), list)
                or len(record["reviews"]) > 10000):
            raise ValueError("signed_qa_registry_record_invalid")
        raw_key = base64.b64decode(trusted_public_key_b64, validate=True)
        signature = base64.b64decode(envelope["signature_ed25519"], validate=True)
        if len(raw_key) != 32 or len(signature) != 64:
            raise ValueError("signed_qa_registry_signature_length_invalid")
        Ed25519PublicKey.from_public_bytes(raw_key).verify(signature, _canonical(record))
        return record
    except InvalidSignature as exc:
        raise ValueError("signed_qa_registry_signature_invalid") from exc
    except (TypeError, KeyError, json.JSONDecodeError) as exc:
        raise ValueError("signed_qa_registry_envelope_invalid") from exc


def sign_qa_registry(record, private_key_path, trusted_public_key_b64):
    """Offline QA-custodian signing helper; never creates or edits review verdicts."""
    import os
    import stat
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    secret = Path(private_key_path)
    if (not secret.is_file() or secret.is_symlink()
            or not 0 < secret.stat().st_size <= 16384):
        raise ValueError("qa_private_key_unavailable")
    if os.name == "posix" and stat.S_IMODE(secret.stat().st_mode) & 0o077:
        raise ValueError("qa_private_key_permissions_not_private")
    private = serialization.load_pem_private_key(secret.read_bytes(), password=None)
    if not isinstance(private, Ed25519PrivateKey):
        raise ValueError("qa_signing_key_must_be_ed25519")
    raw_public = base64.b64decode(trusted_public_key_b64, validate=True)
    derived = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    if len(raw_public) != 32 or raw_public != derived:
        raise ValueError("qa_signing_key_does_not_match_trusted_public_key")
    if (not isinstance(record, dict) or set(record) != {"schema", "reviews"}
            or record.get("schema") != "astra.qa.registry.v1"
            or not isinstance(record.get("reviews"), list)
            or len(record["reviews"]) > 10000):
        raise ValueError("qa_registry_record_invalid")
    return {
        "schema": "astra.qa.registry.signed.v1",
        "record": record,
        "signature_ed25519": base64.b64encode(private.sign(_canonical(record))).decode("ascii"),
    }
