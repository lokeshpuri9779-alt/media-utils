"""Supply bridge: ranked caption-lane review packages -> publisher supply queue.

Owner decision 2027-01-01: bridge ranked nine-lane (now seven active lanes;
money/trending retired) review packages toward the publisher to relieve
V2 story-supply starvation. The bridge ONLY queues packages for the
existing signed-authorisation chain (independent full-video review ->
second-person editorial -> AV QA -> production approval -> release +
single-upload authorisations). It never approves, never marks
production-ready, never publishes, and every queued entry stays
``publisher_eligible: False`` / ``approved: False``.

Fail-closed admission, all required:
- explicit review-only flags (approved/production_ready/published False);
- active (non-retired) lane, title+premise, planner score >= threshold;
- media QA verdict present and passed (``passed: True``, no failures);
- originality verdict present, passed and not blocked;
- copyright attestation present (``copyright_attestation`` with
  ``original: True`` and a non-empty ``attested_by``);
- factual lanes carry a source pack;
- not a duplicate of history or of the existing queue (title/fingerprint);
- quota-aware: estimated upload units for queued entries must fit the
  supplied remaining budget; overflow is deferred, never queued.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from astra_v2.nine_lane_planner import (
    LANE_PROFILES, RETIRED_LANES, score_candidate,
)

# Historical YouTube Data API upload cost; configurable because quota
# buckets change. Estimate only -- the publisher's own quota ledger and
# signed authorisation remain authoritative at upload time.
DEFAULT_UPLOAD_UNITS_ESTIMATE = 1600
QUEUE_STATUS = "awaiting_signed_authorisation"


def _fingerprint(candidate: dict) -> str:
    fp = candidate.get("premise_fingerprint") or candidate.get("fingerprint")
    if isinstance(fp, str) and fp.strip():
        return fp.strip()
    basis = f"{candidate.get('title','')}|{candidate.get('premise','')}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()


def _title_key(candidate: dict) -> str:
    return " ".join(str(candidate.get("title") or "").lower().split())


def _gate_failures(candidate: dict) -> list[str]:
    failures = []
    if any(candidate.get(flag) is not False
           for flag in ("approved", "production_ready", "published")):
        failures.append("review-only flags not explicitly false")
    lane = candidate.get("lane") or candidate.get("content_type")
    if lane in RETIRED_LANES:
        failures.append("retired lane (money/trending dropped 2027-01-01)")
    elif lane not in LANE_PROFILES:
        failures.append(f"unknown lane: {lane!r}")
    media_qa = candidate.get("media_qa")
    if not isinstance(media_qa, dict) or media_qa.get("passed") is not True \
            or media_qa.get("failures"):
        failures.append("media QA verdict missing or not passed")
    originality = candidate.get("originality")
    if not isinstance(originality, dict) \
            or originality.get("passed") is not True \
            or originality.get("blocked") is not False:
        failures.append("originality verdict missing, blocked or not passed")
    attestation = candidate.get("copyright_attestation")
    if not isinstance(attestation, dict) \
            or attestation.get("original") is not True \
            or not str(attestation.get("attested_by") or "").strip():
        failures.append("copyright attestation missing or incomplete")
    profile = LANE_PROFILES.get(lane)
    if profile and profile.factual and not (
            candidate.get("sources") or candidate.get("source_pack")):
        failures.append("factual lane without source pack")
    return failures


def bridge_supply(candidates: list[dict], history: list[dict] | None = None,
                  *, existing_queue: list[dict] | None = None,
                  quota_budget_units: int = 0,
                  upload_units_estimate: int = DEFAULT_UPLOAD_UNITS_ESTIMATE,
                  min_score: float = 55.0,
                  max_queue: int = 14) -> dict:
    """Rank gate-passing packages into an approval queue. Fail-closed:
    any doubt rejects or defers; nothing is approved or published."""
    if quota_budget_units < 0 or upload_units_estimate < 1 or max_queue < 1:
        raise ValueError("quota/max_queue parameters must be positive")
    history = [h for h in (history or []) if isinstance(h, dict)]
    existing_queue = [q for q in (existing_queue or []) if isinstance(q, dict)]
    seen_titles = {_title_key(h) for h in history} | \
        {_title_key(q) for q in existing_queue}
    seen_fps = {str(h.get("fingerprint") or "") for h in history} | \
        {str(q.get("fingerprint") or "") for q in existing_queue}
    seen_titles.discard(""); seen_fps.discard("")

    admitted, rejected = [], []
    for cand in candidates:
        if not isinstance(cand, dict):
            rejected.append({"reason": "not an object"})
            continue
        lane = cand.get("lane") or cand.get("content_type")
        normalised = {**cand, "lane": lane}
        failures = _gate_failures(normalised)
        if _title_key(cand) in seen_titles:
            failures.append("duplicate title vs history/queue")
        if _fingerprint(cand) in seen_fps:
            failures.append("duplicate fingerprint vs history/queue")
        if failures:
            rejected.append({"title": cand.get("title"), "lane": lane,
                             "reasons": failures})
            continue
        try:
            scored = score_candidate(normalised, history)
        except ValueError as exc:
            rejected.append({"title": cand.get("title"), "lane": lane,
                             "reasons": [str(exc)]})
            continue
        if scored["score"] < min_score:
            rejected.append({"title": cand.get("title"), "lane": lane,
                             "reasons": [f"score {scored['score']} < {min_score}"]})
            continue
        seen_titles.add(_title_key(cand))
        seen_fps.add(_fingerprint(cand))
        admitted.append((scored, normalised))

    admitted.sort(key=lambda pair: -pair[0]["score"])
    queue, deferred = [], []
    units_reserved = 0
    for scored, cand in admitted:
        if len(existing_queue) + len(queue) >= max_queue:
            deferred.append({"title": cand.get("title"),
                             "reason": "supply queue at max_queue cap"})
            continue
        if units_reserved + upload_units_estimate > quota_budget_units:
            deferred.append({"title": cand.get("title"),
                             "reason": "insufficient quota budget estimate"})
            continue
        units_reserved += upload_units_estimate
        # Preserve the gate evidence this bridge actually verified, plus
        # the rendered artifact identity when the candidate carries it,
        # so a signed publish manifest can be built from the queue
        # without re-trusting unverified claims.  Missing hash/duration
        # stays missing (manifest admission then fails closed); planned
        # target_seconds is never passed off as a rendered duration.
        content_hash = cand.get("content_sha256") or cand.get("sha256")
        duration = cand.get("duration_s")
        queue.append({
            "title": cand.get("title"), "lane": scored["lane"],
            "premise": cand.get("premise"),
            "fingerprint": _fingerprint(cand),
            "score": scored["score"],
            "target_seconds": scored["target_seconds"],
            "status": QUEUE_STATUS,
            "approved": False, "production_ready": False,
            "published": False, "publisher_eligible": False,
            "review_required": True,
            "quota_units_estimate": upload_units_estimate,
            "gates": {
                "media_qa": True,
                "originality": True,
                "copyright_attestation": True,
                "factual_sources": True if (
                    cand.get("sources") or cand.get("source_pack"))
                    else "not_applicable",
                "dedupe": True,
            },
            "content_sha256": content_hash if (
                isinstance(content_hash, str)
                and len(content_hash) == 64) else None,
            "duration_s": duration if isinstance(
                duration, (int, float)) else None,
            "motion_qa": cand.get("motion_qa") if isinstance(
                cand.get("motion_qa"), dict) else None,
            "next_step": "signed authorisation chain: independent review -> "
                         "editorial -> AV QA -> production approval -> "
                         "release + single-upload authorisation",
        })
    return {
        "queue": queue, "deferred": deferred, "rejected": rejected,
        "quota_units_reserved_estimate": units_reserved,
        "publisher_eligible": False, "review_required": True,
        "note": "Bridge queues for signed authorisation only; it never "
                "approves or publishes.",
    }


def write_queue_atomic(path: str | Path, result: dict) -> Path:
    """Persist a bridge result atomically (fsync file + directory)."""
    if result.get("publisher_eligible") is not False:
        raise ValueError("refusing to persist a publisher-eligible queue")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    tmp.replace(path)
    dir_fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)
    return path
