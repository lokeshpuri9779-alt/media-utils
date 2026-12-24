"""Offline second-person editorial signoff for authenticated caption Shorts.

This records a distinct editorial decision. It is not production approval,
publisher eligibility, queue insertion, or upload authorization.
"""
from __future__ import annotations

import argparse
import base64
import html
import re
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
from urllib.parse import urlsplit

from astra_v2.caption_handoff_contract import (
    _canonical, _json, _sha256, verify_review_bundle,
)
from astra_v2.github_local_story_generator import SOURCED_FACTUAL_LANES
from astra_v2.caption_batch_aggregator import source_alignment_manifest


def _validate_source_evidence(packet, candidate=None):
    sources = packet.get("research_sources")
    if not isinstance(sources, list) or packet.get("research_source_count") != len(sources):
        raise ValueError("editorial_source_manifest_mismatch")
    lane = packet.get("content_type")
    if not isinstance(lane, str) or not lane:
        raise ValueError("editorial_content_lane_missing")
    if candidate is not None and lane != candidate.get("content_type"):
        raise ValueError("editorial_content_lane_mismatch")
    if candidate is not None:
        candidate_sources = candidate.get("research_sources", [])
        if not isinstance(candidate_sources, list) or sources != candidate_sources:
            raise ValueError("editorial_source_manifest_candidate_mismatch")
    if lane in SOURCED_FACTUAL_LANES:
        if not sources:
            raise ValueError("editorial_factual_source_evidence_missing")
        for source in sources:
            if not isinstance(source, dict):
                raise ValueError("editorial_factual_source_record_invalid")
            title = str(source.get("title") or "").strip()
            publisher = str(source.get("publisher") or source.get("source") or "").strip()
            publisher_domain = str(source.get("publisher_domain") or "").strip().lower().lstrip(".")
            summary = str(source.get("summary") or "").strip()
            summary_text = html.unescape(re.sub(r"<[^>]+>", " ", summary))
            summary_text = " ".join(summary_text.split())
            parsed = urlsplit(str(source.get("url") or "").strip())
            host = (parsed.hostname or "").lower()
            direct_publisher_url = bool(
                publisher_domain and (host == publisher_domain or host.endswith("." + publisher_domain))
            )
            substantive_summary = (
                len(summary_text) >= 80
                and summary_text.casefold() != title.casefold()
                and title.casefold() not in summary_text.casefold()
            )
            if (not title or not publisher or not direct_publisher_url or not substantive_summary
                    or parsed.scheme not in {"https", "http"} or not host):
                raise ValueError("editorial_factual_source_record_invalid")
    alignment = packet.get("source_alignment")
    if candidate is not None:
        expected_alignment = source_alignment_manifest(candidate)
        if alignment != expected_alignment:
            raise ValueError("editorial_claim_source_alignment_manifest_mismatch")
    if lane in SOURCED_FACTUAL_LANES:
        if not isinstance(alignment, dict):
            raise ValueError("editorial_claim_source_alignment_manifest_missing")
        if alignment.get("method") != "summary_lexical_overlap_triage_v1":
            raise ValueError("editorial_claim_source_alignment_manifest_mismatch")
        if not alignment.get("all_factual_claims_have_candidate_source"):
            raise ValueError("editorial_claim_source_alignment_missing")
    checks = packet.get("editorial_review", {}).get("checks", {})
    expected = "pending" if lane in SOURCED_FACTUAL_LANES else "not_applicable"
    if checks.get("claim_and_source_verification") != expected:
        raise ValueError("editorial_source_verification_applicability_mismatch")


CHECKS = (
    "content_accuracy",
    "claim_and_source_verification",
    "title_and_description",
    "audience_and_policy_suitability",
    "audio_and_caption_readability",
    "rights_and_originality",
)


def _load_key(private_key_path, trusted_public_key_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    secret = Path(private_key_path)
    if not secret.is_file() or not 0 < secret.stat().st_size <= 16384:
        raise ValueError("editorial_private_key_unavailable")
    if os.name == "posix" and stat.S_IMODE(secret.stat().st_mode) & 0o077:
        raise ValueError("editorial_private_key_permissions_not_private")
    loaded = serialization.load_pem_private_key(secret.read_bytes(), password=None)
    if not isinstance(loaded, Ed25519PrivateKey):
        raise ValueError("editorial_key_must_be_ed25519")
    public_key = Path(trusted_public_key_path).read_text(encoding="ascii").strip()
    raw = base64.b64decode(public_key, validate=True)
    derived = loaded.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    if len(raw) != 32 or raw != derived:
        raise ValueError("editorial_key_not_trusted")
    return loaded, public_key


def sign_caption_editorial_approval(*, bundle_dir, independent_public_key,
                                    editorial_private_key, editorial_public_key,
                                    reviewer_id, checklist, output_path=None):
    root = Path(bundle_dir)
    verification = verify_review_bundle(root, independent_public_key)
    candidate = _json(root / "candidate.json")
    packet_path = root / "production-review-packet.json"
    packet = _json(packet_path)
    _validate_source_evidence(packet, candidate)
    if packet.get("packet_type") != "caption_short_production_review":
        raise ValueError("editorial_packet_type_invalid")
    for flag in ("production_approval", "production_ready", "publisher_eligible", "published"):
        if packet.get(flag) is not False:
            raise ValueError("editorial packet must remain non-production-approved")
    for field, expected in (
        ("candidate_id", verification["candidate_id"]),
        ("candidate_sha256", verification["candidate_sha256"]),
        ("video_sha256", verification["video_sha256"]),
        ("captions_sha256", verification["captions_sha256"]),
        ("independent_reviewer_id", verification["reviewer_id"]),
    ):
        if packet.get(field) != expected:
            raise ValueError("editorial packet evidence mismatch")
    if not isinstance(reviewer_id, str) or not re.fullmatch(
            r"[A-Za-z0-9_.-]{3,100}", reviewer_id):
        raise ValueError("invalid_editorial_reviewer_identity")
    if reviewer_id == verification["reviewer_id"]:
        raise ValueError("editorial_reviewer_must_be_independent_of_video_reviewer")
    if not isinstance(checklist, dict) or set(checklist) != set(CHECKS):
        raise ValueError("editorial_checklist_schema_invalid")
    expected_checks = packet.get("editorial_review", {}).get("checks", {})
    for item in CHECKS:
        value = checklist.get(item)
        if expected_checks.get(item) == "not_applicable":
            if value != "not_applicable":
                raise ValueError("editorial_checklist_applicability_mismatch")
        elif value is not True:
            raise ValueError("editorial_checklist_incomplete")
    output = Path(output_path) if output_path else root / "editorial-decision.json"
    if output.resolve() != (root / "editorial-decision.json").resolve():
        raise ValueError("editorial_decision_must_stay_inside_bundle")
    if output.exists():
        raise ValueError("editorial_decision_already_exists")
    private, public_key = _load_key(editorial_private_key, editorial_public_key)
    record = {
        "schema_version": 1,
        "candidate_id": verification["candidate_id"],
        "production_review_packet_sha256": _sha256(packet_path),
        "candidate_sha256": verification["candidate_sha256"],
        "video_sha256": verification["video_sha256"],
        "captions_sha256": verification["captions_sha256"],
        "editorial_reviewer_id": reviewer_id,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "decision": "approve",
        "complete_editorial_review": True,
        "checklist": checklist,
    }
    signed = {
        "record": record,
        "signature_ed25519": base64.b64encode(
            private.sign(_canonical(record))).decode("ascii"),
    }
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(signed, sort_keys=True, indent=2) + "\n")
        result = verify_caption_editorial_approval(
            root, independent_public_key, public_key)
        if result.get("verified") is not True:
            raise ValueError("editorial_signature_validation_failed")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {
        "status": "editorial_review_signed",
        "candidate_id": verification["candidate_id"],
        "editorial_reviewer_id": reviewer_id,
        "signature_verified": True,
        "editorial_approval_recorded": True,
        "production_approval": False,
        "production_ready": False,
        "publisher_eligible": False,
        "published": False,
    }


def verify_caption_editorial_approval(bundle_dir, independent_public_key,
                                      editorial_public_key_b64):
    root = Path(bundle_dir)
    verification = verify_review_bundle(root, independent_public_key)
    packet_path = root / "production-review-packet.json"
    decision_path = root / "editorial-decision.json"
    packet = _json(packet_path)
    candidate = _json(root / "candidate.json")
    _validate_source_evidence(packet, candidate)
    document = _json(decision_path)
    if set(document) != {"record", "signature_ed25519"}:
        raise ValueError("editorial_decision_schema_invalid")
    record = document["record"]
    required = {
        "schema_version", "candidate_id", "production_review_packet_sha256",
        "candidate_sha256", "video_sha256", "captions_sha256",
        "editorial_reviewer_id", "reviewed_at", "decision",
        "complete_editorial_review", "checklist",
    }
    if not isinstance(record, dict) or set(record) != required:
        raise ValueError("editorial_record_schema_invalid")
    if (record.get("schema_version") != 1 or type(record.get("schema_version")) is not int
            or record.get("decision") != "approve"
            or record.get("complete_editorial_review") is not True):
        raise ValueError("editorial_review_not_approved")
    reviewer = record.get("editorial_reviewer_id")
    if (not isinstance(reviewer, str)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{3,100}", reviewer)
            or reviewer == verification["reviewer_id"]):
        raise ValueError("editorial_reviewer_identity_invalid")
    timestamp = record.get("reviewed_at")
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("editorial_timestamp_timezone_required")
    except (AttributeError, ValueError, OverflowError) as exc:
        raise ValueError("editorial_timestamp_invalid") from exc
    expected = {
        "candidate_id": verification["candidate_id"],
        "production_review_packet_sha256": _sha256(packet_path),
        "candidate_sha256": verification["candidate_sha256"],
        "video_sha256": verification["video_sha256"],
        "captions_sha256": verification["captions_sha256"],
    }
    if any(record.get(k) != v for k, v in expected.items()):
        raise ValueError("editorial_evidence_hash_mismatch")
    if (packet.get("independent_reviewer_id") != verification["reviewer_id"]
            or packet.get("editorial_review", {}).get("status") != "pending"):
        raise ValueError("editorial_packet_independent_review_mismatch")
    checklist = record.get("checklist")
    if not isinstance(checklist, dict) or set(checklist) != set(CHECKS):
        raise ValueError("editorial_checklist_schema_invalid")
    packet_checks = packet.get("editorial_review", {}).get("checks", {})
    for item in CHECKS:
        if packet_checks.get(item) == "not_applicable":
            if checklist.get(item) != "not_applicable":
                raise ValueError("editorial_checklist_applicability_mismatch")
        elif checklist.get(item) is not True:
            raise ValueError("editorial_checklist_incomplete")
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        raw_key = base64.b64decode(editorial_public_key_b64, validate=True)
        signature = base64.b64decode(document["signature_ed25519"], validate=True)
        if len(raw_key) != 32 or len(signature) != 64:
            raise ValueError("editorial_signature_length_invalid")
        Ed25519PublicKey.from_public_bytes(raw_key).verify(signature, _canonical(record))
    except (ValueError, TypeError, InvalidSignature) as exc:
        raise ValueError("editorial_signature_invalid") from exc
    return {
        "status": "editorial_approval_verified_not_production_approved",
        "verified": True,
        "candidate_id": verification["candidate_id"],
        "editorial_reviewer_id": reviewer,
        "editorial_approval_recorded": True,
        "production_approval": False,
        "production_ready": False,
        "publisher_eligible": False,
        "published": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--independent-public-key", required=True)
    parser.add_argument("--editorial-private-key", required=True)
    parser.add_argument("--editorial-public-key", required=True)
    parser.add_argument("--reviewer-id", required=True)
    parser.add_argument("--checklist", required=True)
    args = parser.parse_args(argv)
    result = sign_caption_editorial_approval(
        bundle_dir=args.bundle,
        independent_public_key=Path(args.independent_public_key).read_text().strip(),
        editorial_private_key=args.editorial_private_key,
        editorial_public_key=args.editorial_public_key,
        reviewer_id=args.reviewer_id,
        checklist=_json(Path(args.checklist)),
    )
    print("ASTRA_CAPTION_EDITORIAL_SIGNED=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
