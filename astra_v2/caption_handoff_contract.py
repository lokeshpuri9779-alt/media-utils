"""Fail-closed authenticated review contract for caption-only Shorts.

A valid bundle proves that an independent reviewer signed off on the exact
candidate and complete MP4. It is NOT production approval or upload authority.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
from datetime import datetime
from pathlib import Path

from astra_v2.caption_duration_profiles import (
    LEGACY_REVIEW, profile_for, validate_duration_profile,
)

_RECORD_KEYS = frozenset({
    "schema_version", "candidate_id", "candidate_sha256", "video_sha256",
    "reviewer_id", "reviewed_at", "decision", "complete_video_reviewed", "captions_sha256",
})


def _json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def verify_review_bundle(bundle_dir: str | Path, public_key_b64: str) -> dict:
    """Verify exact candidate/MP4 hashes and an Ed25519 full-video review.

    Signed decision file schema: {"record": {...}, "signature_ed25519": "..."}.
    The trusted public key is supplied out-of-band by the deployment operator.
    """
    root = Path(bundle_dir)
    candidate = _json(root / "candidate.json")
    document = _json(root / "review-decision.json")
    review = _json(root / "rayvan-short.review.json")
    captions = _json(root / "rayvan-short.captions.json")
    video_path = root / "rayvan-short.mp4"

    for flag in ("approved", "production_ready", "published"):
        if candidate.get(flag) is not False:
            raise ValueError(f"candidate {flag} must remain false")
        if review.get(flag) is not False:
            raise ValueError(f"render review {flag} must remain false")

    if set(document) != {"record", "signature_ed25519"}:
        raise ValueError("signed review document schema is invalid")
    record = document.get("record")
    signature_b64 = document.get("signature_ed25519")
    if not isinstance(record, dict) or set(record) != _RECORD_KEYS:
        raise ValueError("signed review record schema is invalid")
    if type(record.get("schema_version")) is not int or record["schema_version"] != 1:
        raise ValueError("signed review schema version is invalid")
    if record.get("decision") != "approve" or record.get("complete_video_reviewed") is not True:
        raise ValueError("independent full-video review is not approved")
    reviewer = record.get("reviewer_id")
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("authenticated reviewer identity is missing")
    reviewed_at = record.get("reviewed_at")
    if not isinstance(reviewed_at, str):
        raise ValueError("review timestamp is missing")
    try:
        parsed = datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("review timestamp must include timezone")
    except (ValueError, OverflowError) as exc:
        raise ValueError("review timestamp is invalid") from exc

    candidate_id = candidate.get("content_id") or candidate.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        raise ValueError("candidate identity is missing")
    if record.get("candidate_id") != candidate_id or review.get("candidate_id") != candidate_id:
        raise ValueError("candidate identity mismatch")
    candidate_digest = hashlib.sha256(_canonical(candidate)).hexdigest()
    if record.get("candidate_sha256") != candidate_digest:
        raise ValueError("candidate hash does not match signed review")
    if not video_path.is_file() or video_path.stat().st_size < 1024:
        raise ValueError("review MP4 is missing or too small")
    video_digest = _sha256(video_path)
    if record.get("video_sha256") != video_digest or review.get("video_sha256") != video_digest:
        raise ValueError("MP4 hash does not match signed review")

    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        if not isinstance(public_key_b64, str) or not public_key_b64.strip():
            raise ValueError("trusted reviewer public key is missing")
        raw_key = base64.b64decode(public_key_b64, validate=True)
        raw_signature = base64.b64decode(signature_b64, validate=True)
        if len(raw_key) != 32 or len(raw_signature) != 64:
            raise ValueError("review key or signature has invalid length")
        Ed25519PublicKey.from_public_bytes(raw_key).verify(
            raw_signature, _canonical(record))
    except (ValueError, TypeError, binascii.Error, InvalidSignature) as exc:
        raise ValueError("independent reviewer signature is invalid") from exc
    except ImportError as exc:
        raise ValueError("cryptography dependency is unavailable") from exc

    captions_digest = _sha256(root / "rayvan-short.captions.json")
    if record.get("captions_sha256") != captions_digest:
        raise ValueError("caption sidecar hash does not match signed review")

    render = review.get("render")
    if not isinstance(render, dict) or render.get("quality_check") != "passed":
        raise ValueError("renderer quality check did not pass")
    if render.get("published") is not False or render.get("resolution") != "1080x1920":
        raise ValueError("render must confirm unpublished 1080x1920 portrait output")
    duration = captions.get("duration_seconds")
    rows = captions.get("captions")
    duration_profile = profile_for(candidate)
    if captions.get("caption_duration_profile", LEGACY_REVIEW) != duration_profile:
        raise ValueError("candidate and caption duration profiles do not match")
    if render.get("caption_duration_profile", LEGACY_REVIEW) != duration_profile:
        raise ValueError("candidate and render duration profiles do not match")
    if captions.get("fps") != 30 or not isinstance(rows, list) or not rows:
        raise ValueError("caption sidecar is incomplete")
    if (captions.get("burned_in") is not True
            or captions.get("overlay_method") != "ffmpeg_video_overlay"
            or captions.get("caption_coverage_complete") is not True
            or render.get("burned_in_captions") is not True
            or render.get("caption_coverage_complete") is not True):
        raise ValueError("burned-in caption evidence is incomplete")
    captioned_words = sum(
        len(str(row.get("caption") or "").split())
        for row in rows if isinstance(row, dict)
    )
    if (type(captions.get("captioned_words")) is not int
            or captions["captioned_words"] != captioned_words
            or captioned_words <= 0):
        raise ValueError("burned-in caption word coverage is invalid")
    validate_duration_profile(candidate, duration)
    if len(rows) != render.get("caption_count"):
        raise ValueError("caption count does not match render report")
    render_duration = render.get("duration_seconds")
    if (isinstance(render_duration, bool) or not isinstance(render_duration, (int, float))
            or not math.isfinite(float(render_duration))
            or abs(float(render_duration) - float(duration)) > 0.1):
        raise ValueError("caption duration does not match render report")
    previous_end = 0.0
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not str(row.get("caption") or "").strip():
            raise ValueError(f"caption {index} has no text")
        start, end = row.get("start"), row.get("end")
        if (isinstance(start, bool) or isinstance(end, bool)
                or not isinstance(start, (int, float)) or not isinstance(end, (int, float))
                or not math.isfinite(float(start)) or not math.isfinite(float(end))
                or start < previous_end or end <= start or end > float(duration) + 0.1):
            raise ValueError(f"caption {index} timing is invalid")
        previous_end = float(end)
    return {
        "status": "authenticated_review_verified_not_production_approved",
        "candidate_id": candidate_id,
        "candidate_sha256": candidate_digest,
        "video_sha256": video_digest,
        "captions_sha256": captions_digest,
        "reviewer_id": reviewer,
        "caption_count": len(rows),
        "duration_seconds": round(float(duration), 3),
        "caption_duration_profile": duration_profile,
        "burned_in_caption_evidence": True,
        "caption_coverage_complete": captions.get("caption_coverage_complete") is True,
        "captioned_words": captioned_words,
        "eligible_for_production_review": True,
        "production_approved": False,
        "publisher_eligible": False,
        "published": False,
    }
