"""Fail-closed second-stage admission for reviewed caption-only Shorts.

Requires an independently recorded editorial approval AND a separate audiovisual
QA approval. Both bind to the exact candidate, video, and editorial packet.
The resulting receipt is evidence for a future adapter review only: it never
sets production_ready, publisher_eligible, queue state, or published.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

from astra_v2.caption_handoff_contract import _canonical, _json, verify_review_bundle
from astra_v2.warehouse_qa_evidence import qa_evidence_digest, verify_qa_claim
from astra_v2.caption_editorial_signoff import verify_caption_editorial_approval

def _read_registry(path: str | Path, schema: str) -> dict:
    target = Path(path)
    if (not target.is_file() or target.is_symlink()
            or target.stat().st_size > 4 * 1024 * 1024):
        raise ValueError("trusted_review_registry_missing_or_invalid")
    value = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("schema") != schema:
        raise ValueError("trusted_review_registry_schema_invalid")
    reviews = value.get("reviews")
    if not isinstance(reviews, list) or len(reviews) > 10000:
        raise ValueError("trusted_review_registry_entries_invalid")
    return value


def _aware_timestamp(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.tzinfo is not None and parsed.utcoffset() is not None
    except (ValueError, OverflowError):
        return False


def build_caption_admission_receipt(
    bundle_dir: str | Path,
    public_key_b64: str,
    editorial_public_key_b64: str,
    qa_registry_path: str | Path,
    output_path: str | Path | None = None,
) -> dict:
    """Verify reviewer, editorial, and audiovisual QA evidence for one bundle.

    The editorial signature is verified against its trusted public key. The QA
    registry must be a trusted, access-controlled input outside the bundle.
    The QA verifier additionally inspects the real MP4.
    """
    root = Path(bundle_dir)
    review = verify_review_bundle(root, public_key_b64)
    packet_path = root / "production-review-packet.json"
    packet = _json(packet_path)
    candidate_id = review["candidate_id"]
    if packet.get("candidate_id") != candidate_id:
        raise ValueError("editorial_packet_candidate_mismatch")
    if (packet.get("candidate_sha256") != review["candidate_sha256"]
            or packet.get("video_sha256") != review["video_sha256"]
            or packet.get("captions_sha256") != review["captions_sha256"]):
        raise ValueError("editorial_packet_review_bundle_mismatch")
    if packet.get("caption_duration_profile") != review["caption_duration_profile"]:
        raise ValueError("editorial_packet_duration_profile_mismatch")
    if packet.get("production_approval") is not False or packet.get("production_ready") is not False:
        raise ValueError("editorial_packet_must_remain_unapproved")
    packet_digest = hashlib.sha256(_canonical(packet)).hexdigest()

    editorial_verification = verify_caption_editorial_approval(
        root, public_key_b64, editorial_public_key_b64
    )
    if editorial_verification.get("verified") is not True:
        raise ValueError("caption_editorial_signature_not_verified")
    editorial_document = _json(root / "editorial-decision.json")
    editorial = editorial_document["record"]
    if editorial.get("decision") != "approve":
        raise ValueError("caption_editorial_review_not_approved")
    approval_digest = hashlib.sha256(_canonical(editorial)).hexdigest()

    qa_registry = _read_registry(qa_registry_path, "astra.qa.registry.v1")
    qa_matches = [
        item for item in qa_registry["reviews"]
        if isinstance(item, dict) and item.get("content_id") == candidate_id
    ]
    if len(qa_matches) != 1:
        raise ValueError("caption_av_qa_review_missing_or_ambiguous")
    qa_record = qa_matches[0]
    qa_reviewer = qa_record.get("reviewer")
    if not isinstance(qa_reviewer, str) or not qa_reviewer.strip():
        raise ValueError("caption_av_qa_reviewer_identity_missing")
    qa_identity = qa_reviewer.strip().casefold()
    prior_reviewers = {
        review["reviewer_id"].strip().casefold(),
        editorial["editorial_reviewer_id"].strip().casefold(),
    }
    if qa_identity in prior_reviewers:
        raise ValueError("caption_av_qa_reviewer_must_be_independent")
    qa_digest = qa_evidence_digest(qa_record)
    qa_claim = {
        "content_id": candidate_id,
        "approval_digest": approval_digest,
        "qa_digest": qa_digest,
    }
    # The existing trusted QA verifier checks reviewer decision, notes, exact
    # MP4 hash, approval binding, QA digest, and real media integrity.
    qa_candidate = {
        "content_id": candidate_id,
        "format": "short",
        "sha256": review["video_sha256"],
    }
    verify_qa_claim(
        qa_claim, qa_candidate, root / "rayvan-short.mp4", qa_registry_path
    )

    output = Path(output_path) if output_path else root / "caption-admission-receipt.json"
    if output.resolve() != (root / "caption-admission-receipt.json").resolve():
        raise ValueError("caption admission receipt must stay inside the review bundle")
    record = {
        "schema": "astra.caption.admission.v1",
        "candidate_id": candidate_id,
        "candidate_sha256": review["candidate_sha256"],
        "video_sha256": review["video_sha256"],
        "captions_sha256": review["captions_sha256"],
        "caption_duration_profile": review["caption_duration_profile"],
        "editorial_packet_sha256": packet_digest,
        "independent_video_reviewer": review["reviewer_id"],
        "editorial_reviewer": editorial["editorial_reviewer_id"],
        "editorial_approval_digest": approval_digest,
        "editorial_decision_sha256": hashlib.sha256(_canonical(editorial_document)).hexdigest(),
        "av_qa_digest": qa_digest,
        "admission_status": "eligible_for_production_adapter_review",
        "production_approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "published": False,
        "queue_written": False,
        "next_action": "separate_publisher_adapter_review_required",
    }
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(record, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {
        "status": record["admission_status"],
        "candidate_id": candidate_id,
        "editorial_review_verified": True,
        "av_qa_verified": True,
        "production_approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "published": False,
        "queue_written": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--independent-public-key", required=True)
    parser.add_argument("--editorial-public-key", required=True)
    parser.add_argument("--qa-registry", required=True)
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    independent_key = Path(args.independent_public_key).read_text(encoding="ascii").strip()
    editorial_key = Path(args.editorial_public_key).read_text(encoding="ascii").strip()
    result = build_caption_admission_receipt(
        args.bundle, independent_key, editorial_key, args.qa_registry, args.output
    )
    print("ASTRA_CAPTION_ADMISSION=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
