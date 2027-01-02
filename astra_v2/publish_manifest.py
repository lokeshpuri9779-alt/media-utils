"""Signed publish manifest: batch authorisation without weakening gates.

Problem: nine-lane packages queue as ``awaiting_signed_authorisation`` and
long-form compiles wait for a signed approval, so publishing every long
video + Short needs one manual sign-off per video.  Removing sign-off
entirely (the PR #1696 direction) weakens the publication gate and is not
acceptable.

Design: keep every existing gate, but let ONE signed authorisation cover
an exact, hash-bound manifest of specific packages:

1. ``build_manifest`` admits only packages with complete gate evidence
   (media QA, originality, copyright attestation, factual sources or an
   explicit not-applicable, dedupe), a content hash, a live lane, and --
   for long-form -- bridge narration, rights attestation, >=3 chapters
   and an 8-12 minute duration.  Near-static motion QA rejects a package
   here (opt-in strengthening; the publisher gate is untouched).
2. Caps are fail-closed: per-day Shorts/long-form caps, per-lane cap,
   retired lanes excluded, and a quota-unit budget that must cover the
   upload estimate for every admitted package.
3. The manifest is canonicalised and SHA-256 hashed.  An authorisation is
   valid only if it names that exact hash, its scope is exactly the
   manifest package ids (no additions, no blanket approval), it is
   unexpired and unrevoked, and a signer is recorded.
4. This module never uploads, never approves and never sets
   ``publisher_eligible``.  With a valid authorisation it only marks the
   manifest ``ready_for_publisher``; the existing publisher must still
   re-verify the hash, reserve quota in its own ledger, honour its kill
   switch, and write back a verified receipt per upload.

Anything missing or ambiguous rejects the package (or the whole
authorisation) with a named reason -- fail closed, never fail open.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

RETIRED_LANES = frozenset({"money_business", "trending_topics"})
REQUIRED_GATES = (
    "media_qa",
    "originality",
    "copyright_attestation",
    "factual_sources",
    "dedupe",
)
DEFAULT_UPLOAD_UNITS_ESTIMATE = 1600
MANIFEST_STATUS_AWAITING = "awaiting_signed_authorisation"
MANIFEST_STATUS_READY = "ready_for_publisher"


def _package_id(entry: dict) -> str:
    for key in ("package_id", "id", "fingerprint"):
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _gate_value(entry: dict, gate: str):
    gates = entry.get("gates")
    if isinstance(gates, dict) and gate in gates:
        return gates[gate]
    return entry.get(gate)


def _validate_entry(entry: dict) -> list[str]:
    reasons: list[str] = []
    if not isinstance(entry, dict):
        return ["entry_not_a_dict"]
    if not _package_id(entry):
        reasons.append("missing_package_id")
    content_hash = entry.get("content_sha256") or entry.get("sha256")
    if not (isinstance(content_hash, str) and len(content_hash) == 64):
        reasons.append("missing_content_sha256")
    lane = entry.get("lane")
    if lane in RETIRED_LANES:
        reasons.append(f"retired_lane:{lane}")
    for gate in REQUIRED_GATES:
        value = _gate_value(entry, gate)
        # factual_sources may be explicitly not-applicable for fiction;
        # every other gate must be an explicit True.  Missing != pass.
        if gate == "factual_sources" and value == "not_applicable":
            continue
        if value is not True:
            reasons.append(f"gate_not_passed:{gate}")
    motion = entry.get("motion_qa")
    if isinstance(motion, dict) and motion.get("near_static") is True:
        reasons.append("motion_qa_near_static")
    kind = entry.get("kind") or entry.get("format") or "short"
    duration = entry.get("duration_s")
    if kind == "long":
        if entry.get("bridge_narration") is not True:
            reasons.append("long_missing_bridge_narration")
        if entry.get("rights_attestation") is not True:
            reasons.append("long_missing_rights_attestation")
        chapters = entry.get("chapters")
        if not (isinstance(chapters, (list, tuple)) and len(chapters) >= 3):
            reasons.append("long_needs_at_least_3_chapters")
        if not (isinstance(duration, (int, float)) and 480 <= duration <= 720):
            reasons.append("long_duration_outside_8_12min")
    elif kind == "short":
        if not (isinstance(duration, (int, float)) and 15 <= duration <= 60):
            reasons.append("short_duration_outside_15_60s")
    else:
        reasons.append(f"unknown_kind:{kind}")
    return reasons


def build_manifest(
    entries: list[dict],
    *,
    quota_budget_units: int = 0,
    shorts_cap: int = 9,
    long_cap: int = 1,
    per_lane_cap: int = 2,
    upload_units_estimate: int = DEFAULT_UPLOAD_UNITS_ESTIMATE,
) -> dict:
    """Admit gate-complete packages under caps; reject the rest by name."""
    admitted: list[dict] = []
    rejected: list[dict] = []
    seen_ids: set[str] = set()
    lane_counts: dict[str, int] = {}
    kind_counts = {"short": 0, "long": 0}
    quota_needed = 0

    for entry in entries or []:
        pid = _package_id(entry) if isinstance(entry, dict) else ""
        reasons = _validate_entry(entry)
        kind = (entry.get("kind") or entry.get("format") or "short") if isinstance(entry, dict) else "short"
        lane = entry.get("lane") if isinstance(entry, dict) else None
        if pid and pid in seen_ids:
            reasons.append("duplicate_package_id")
        if not reasons:
            if kind_counts.get(kind, 0) >= (long_cap if kind == "long" else shorts_cap):
                reasons.append(f"{kind}_daily_cap_reached")
            elif lane and lane_counts.get(lane, 0) >= per_lane_cap:
                reasons.append(f"lane_cap_reached:{lane}")
            elif quota_needed + upload_units_estimate > quota_budget_units:
                reasons.append("quota_budget_exceeded")
        if reasons:
            rejected.append({"package_id": pid or None, "reasons": reasons})
            continue
        seen_ids.add(pid)
        kind_counts[kind] += 1
        if lane:
            lane_counts[lane] = lane_counts.get(lane, 0) + 1
        quota_needed += upload_units_estimate
        admitted.append(
            {
                "package_id": pid,
                "kind": kind,
                "lane": lane,
                "content_sha256": entry.get("content_sha256") or entry.get("sha256"),
                "duration_s": entry.get("duration_s"),
                "publisher_eligible": False,
                "approved": False,
            }
        )

    manifest = {
        "packages": admitted,
        "rejected": rejected,
        "quota_units_estimate": quota_needed,
        "status": MANIFEST_STATUS_AWAITING,
        "publisher_eligible": False,
        "approved": False,
    }
    manifest["manifest_sha256"] = manifest_hash(manifest)
    return manifest


def manifest_hash(manifest: dict) -> str:
    """Hash only the admitted package identity set, canonically ordered."""
    payload = [
        {
            "package_id": p["package_id"],
            "kind": p["kind"],
            "lane": p.get("lane"),
            "content_sha256": p["content_sha256"],
        }
        for p in sorted(manifest.get("packages", []), key=lambda p: p["package_id"])
    ]
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_authorisation(
    manifest: dict,
    authorisation: dict | None,
    *,
    now: datetime | None = None,
) -> dict:
    """Fail-closed check of a signed authorisation against the manifest.

    Returns the manifest status; never mutates the manifest and never
    marks anything publisher-eligible.
    """
    reasons: list[str] = []
    if not isinstance(authorisation, dict) or not authorisation:
        reasons.append("missing_authorisation")
        authorisation = {}
    if not str(authorisation.get("signer") or "").strip():
        reasons.append("missing_signer")
    if authorisation.get("revoked") is True:
        reasons.append("authorisation_revoked")
    if authorisation.get("manifest_sha256") != manifest.get("manifest_sha256"):
        reasons.append("manifest_hash_mismatch")
    manifest_ids = {p["package_id"] for p in manifest.get("packages", [])}
    scope = authorisation.get("scope_package_ids")
    if not isinstance(scope, (list, tuple)) or set(scope) != manifest_ids:
        reasons.append("scope_not_exactly_manifest_packages")
    if not manifest_ids:
        reasons.append("empty_manifest")
    expires_raw = authorisation.get("expires_at")
    try:
        expires = datetime.fromisoformat(str(expires_raw).replace("Z", "+00:00"))
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        reasons.append("missing_or_invalid_expiry")
    else:
        current = now or datetime.now(timezone.utc)
        if current >= expires:
            reasons.append("authorisation_expired")
    ready = not reasons
    return {
        "status": MANIFEST_STATUS_READY if ready else MANIFEST_STATUS_AWAITING,
        "ready_for_publisher": ready,
        "publisher_eligible": False,
        "reasons": reasons,
    }


def build_manifest_from_bridge_queue(
    bridge_result: dict,
    *,
    quota_budget_units: int = 0,
    shorts_cap: int = 9,
    long_cap: int = 1,
    per_lane_cap: int = 2,
    upload_units_estimate: int = DEFAULT_UPLOAD_UNITS_ESTIMATE,
) -> dict:
    """Build a manifest from a nine-lane supply-bridge queue result.

    Only entries still ``awaiting_signed_authorisation`` with explicit
    ``approved``/``publisher_eligible`` False are converted; anything
    else is rejected by name rather than silently dropped, so a queue
    that was tampered with or already approved cannot slip through.
    Gate evidence, content hash and rendered duration must be present
    on the queue entry (the bridge preserves what it verified);
    ``build_manifest`` re-validates every gate and cap fail-closed.
    """
    entries: list[dict] = []
    pre_rejected: list[dict] = []
    queue = bridge_result.get("queue") if isinstance(bridge_result, dict) else None
    if not isinstance(queue, list):
        queue = []
        pre_rejected.append({"package_id": None,
                             "reasons": ["bridge_queue_missing"]})
    if isinstance(bridge_result, dict) and \
            bridge_result.get("publisher_eligible") is not False:
        pre_rejected.append({"package_id": None,
                             "reasons": ["bridge_result_publisher_eligible"]})
        queue = []
    for item in queue:
        if not isinstance(item, dict):
            pre_rejected.append({"package_id": None,
                                 "reasons": ["queue_entry_not_a_dict"]})
            continue
        pid = _package_id(item)
        reasons = []
        if item.get("status") != MANIFEST_STATUS_AWAITING:
            reasons.append(f"queue_status_not_awaiting:{item.get('status')}")
        if item.get("approved") is not False:
            reasons.append("queue_entry_approved_not_false")
        if item.get("publisher_eligible") is not False:
            reasons.append("queue_entry_publisher_eligible_not_false")
        if reasons:
            pre_rejected.append({"package_id": pid or None,
                                 "reasons": reasons})
            continue
        entries.append({
            "package_id": pid,
            "kind": item.get("kind") or "short",
            "lane": item.get("lane"),
            "content_sha256": item.get("content_sha256"),
            "duration_s": item.get("duration_s"),
            "gates": item.get("gates"),
            "motion_qa": item.get("motion_qa"),
        })
    manifest = build_manifest(
        entries,
        quota_budget_units=quota_budget_units,
        shorts_cap=shorts_cap,
        long_cap=long_cap,
        per_lane_cap=per_lane_cap,
        upload_units_estimate=upload_units_estimate,
    )
    if pre_rejected:
        manifest["rejected"] = pre_rejected + manifest["rejected"]
        manifest["manifest_sha256"] = manifest_hash(manifest)
    return manifest


def publisher_reverify(
    manifest: dict,
    authorisation: dict | None,
    *,
    package_id: str,
    actual_content_sha256: str | None,
    quota_remaining_units: int = 0,
    upload_units_estimate: int = DEFAULT_UPLOAD_UNITS_ESTIMATE,
    kill_switch_engaged: bool = True,
    already_published_package_ids=(),
    now: datetime | None = None,
) -> dict:
    """Publisher-side re-verification for ONE package, fail-closed.

    The publisher must call this immediately before uploading a package
    from a signed manifest.  It re-derives the manifest hash from the
    package list (a stored hash alone is never trusted), re-checks the
    authorisation, binds the upload to the exact rendered bytes via
    ``actual_content_sha256``, and enforces quota headroom, the kill
    switch and duplicate-receipt protection.  Defaults are the safe
    ones: no quota and kill switch engaged, so a caller that forgets
    an argument cannot publish.

    This never uploads and never mutates the manifest; ``may_publish``
    is a single-package, single-moment decision for the existing
    publisher, which still owns quota reservation and the receipt.
    """
    reasons: list[str] = []
    if not isinstance(manifest, dict):
        manifest = {}
        reasons.append("manifest_not_a_dict")
    if manifest.get("manifest_sha256") != manifest_hash(manifest):
        reasons.append("manifest_hash_tampered_or_stale")
    if manifest.get("publisher_eligible") is not False:
        reasons.append("manifest_publisher_eligible_not_false")
    packages = {p.get("package_id"): p
                for p in manifest.get("packages", []) if isinstance(p, dict)}
    package = packages.get(package_id)
    if package is None:
        reasons.append("package_not_in_manifest")
    else:
        if package.get("approved") is not False or \
                package.get("publisher_eligible") is not False:
            reasons.append("package_pre_approved")
        if not actual_content_sha256 or \
                actual_content_sha256 != package.get("content_sha256"):
            reasons.append("content_hash_mismatch")
    auth = verify_authorisation(manifest, authorisation, now=now)
    reasons.extend(f"authorisation:{r}" for r in auth["reasons"])
    if kill_switch_engaged is not False:
        reasons.append("kill_switch_engaged")
    if not isinstance(quota_remaining_units, (int, float)) or \
            quota_remaining_units < upload_units_estimate:
        reasons.append("quota_insufficient")
    if package_id in set(already_published_package_ids or ()):
        reasons.append("already_published")
    return {
        "package_id": package_id,
        "may_publish": not reasons,
        "publisher_eligible": False,
        "reasons": reasons,
    }


def preflight_manifest_packages(
    manifest: dict,
    authorisation: dict | None,
    *,
    actual_content_sha256_by_package: dict | None = None,
    quota_remaining_units: int = 0,
    upload_units_estimate: int = DEFAULT_UPLOAD_UNITS_ESTIMATE,
    kill_switch_engaged: bool = True,
    already_published_package_ids=(),
    now: datetime | None = None,
) -> dict:
    """Report-only preflight of every package in a signed manifest.

    Runs ``publisher_reverify`` per package in manifest order, simulating
    quota consumption so a batch that would exhaust the day's quota
    mid-way is visible before any upload starts.  Defaults stay safe
    (no quota, kill switch engaged, no byte hashes supplied), so a bare
    call blocks everything with named reasons.

    This never uploads, never approves and never mutates the manifest;
    ``may_publish_package_ids`` is a planning verdict for the existing
    publisher, which must still re-verify each package at upload time,
    reserve quota in its own ledger and write back a verified receipt.
    """
    hashes = actual_content_sha256_by_package or {}
    packages = []
    if isinstance(manifest, dict):
        packages = [p for p in manifest.get("packages", [])
                    if isinstance(p, dict) and p.get("package_id")]
    verdicts: list[dict] = []
    quota_left = quota_remaining_units \
        if isinstance(quota_remaining_units, (int, float)) else 0
    for package in packages:
        pid = package["package_id"]
        verdict = publisher_reverify(
            manifest,
            authorisation,
            package_id=pid,
            actual_content_sha256=hashes.get(pid),
            quota_remaining_units=quota_left,
            upload_units_estimate=upload_units_estimate,
            kill_switch_engaged=kill_switch_engaged,
            already_published_package_ids=already_published_package_ids,
            now=now,
        )
        verdicts.append(verdict)
        if verdict["may_publish"]:
            quota_left -= upload_units_estimate
    return {
        "report_only": True,
        "publisher_eligible": False,
        "verdicts": verdicts,
        "may_publish_package_ids": [v["package_id"] for v in verdicts
                                    if v["may_publish"]],
        "blocked_package_ids": [v["package_id"] for v in verdicts
                                if not v["may_publish"]],
        "quota_remaining_units_after": quota_left,
    }
