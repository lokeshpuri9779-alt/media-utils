"""Fail-closed integrity contract for caption-only Shorts review bundles.

This module verifies a review-render bundle only. It deliberately does not
create production approval, publisher artifacts, or upload authorization.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path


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


def verify_review_bundle(bundle_dir: str | Path) -> dict:
    """Verify identity, human review-render receipt, MP4 and caption sidecar.

    Success means the bundle is internally consistent and suitable for a
    subsequent *human production review*. It never means production-approved.
    """
    root = Path(bundle_dir)
    candidate_path = root / "candidate.json"
    decision_path = root / "review-decision.json"
    review_path = root / "rayvan-short.review.json"
    captions_path = root / "rayvan-short.captions.json"
    video_path = root / "rayvan-short.mp4"
    candidate = _json(candidate_path)
    decision = _json(decision_path)
    review = _json(review_path)
    captions = _json(captions_path)

    for key in ("approved", "production_ready", "published"):
        if candidate.get(key) is not False:
            raise ValueError(f"candidate {key} must remain false")
        if review.get(key) is not False:
            raise ValueError(f"render review {key} must remain false")
    if decision.get("decision") != "approve_for_review_render":
        raise ValueError("missing explicit review-render decision")
    if decision.get("production_approved") is not False or decision.get("published") is not False:
        raise ValueError("review-render receipt cannot grant production approval")
    candidate_id = candidate.get("content_id") or candidate.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        raise ValueError("candidate identity is missing")
    if decision.get("candidate_id") != candidate_id or review.get("candidate_id") != candidate_id:
        raise ValueError("candidate identity mismatch across review bundle")
    if not str(decision.get("reviewer") or "").strip():
        raise ValueError("reviewer identity is missing")
    if len(str(decision.get("attestation") or "").strip()) < 12:
        raise ValueError("reviewer attestation is too short")
    if not str(decision.get("generation_run_id") or "").isdigit():
        raise ValueError("source generation run ID is missing")
    canonical = json.dumps(candidate, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":")).encode("utf-8")
    candidate_digest = hashlib.sha256(canonical).hexdigest()
    if decision.get("candidate_sha256") != candidate_digest:
        raise ValueError("candidate hash does not match review-render receipt")
    if not video_path.is_file() or video_path.stat().st_size < 1024:
        raise ValueError("review MP4 is missing or too small")
    video_digest = _sha256(video_path)
    if decision.get("video_sha256") != video_digest or review.get("video_sha256") != video_digest:
        raise ValueError("MP4 hash does not match review evidence")
    render = review.get("render")
    if not isinstance(render, dict) or render.get("quality_check") != "passed":
        raise ValueError("renderer quality check did not pass")
    if render.get("published") is not False:
        raise ValueError("render report must confirm unpublished status")
    if render.get("resolution") != "1080x1920":
        raise ValueError("render must be 1080x1920 portrait")
    rows = captions.get("captions")
    duration = captions.get("duration_seconds")
    if captions.get("fps") != 30 or not isinstance(rows, list) or not rows:
        raise ValueError("caption sidecar is incomplete")
    if (isinstance(duration, bool) or not isinstance(duration, (int, float))
            or not math.isfinite(float(duration)) or not 28 <= duration <= 40):
        raise ValueError("caption duration must be between 28 and 40 seconds")
    if len(rows) != render.get("caption_count"):
        raise ValueError("caption count does not match render report")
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
        "status": "review_render_verified_not_production_approved",
        "candidate_id": candidate_id,
        "candidate_sha256": candidate_digest,
        "video_sha256": video_digest,
        "caption_count": len(rows),
        "duration_seconds": round(float(duration), 3),
        "eligible_for_production_review": True,
        "production_approved": False,
        "publisher_eligible": False,
        "published": False,
    }
