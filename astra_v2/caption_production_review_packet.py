"""Create a review-only production handoff packet from an authenticated caption review.

This module never promotes candidates, sets production_ready, writes queue state,
or authorizes publishing. It prepares a second, editorial review stage only.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path

from astra_v2.caption_handoff_contract import (
    _canonical, _json, verify_review_bundle,
)
from astra_v2.github_local_story_generator import SOURCED_FACTUAL_LANES
from astra_v2.caption_batch_aggregator import source_alignment_manifest


def build_production_review_packet(bundle_dir, public_key_b64, output_path=None):
    root = Path(bundle_dir)
    verification = verify_review_bundle(root, public_key_b64)
    candidate = _json(root / "candidate.json")
    lane = candidate.get("content_type")
    if not isinstance(lane, str) or not lane.strip():
        raise ValueError("caption content lane is missing")

    # Packet creation remains review-only even when evidence is incomplete.
    # Factual lanes record source-summary relevance triage for the later signoff gate;
    # lexical overlap is not verification.
    sources = candidate.get("research_sources", [])
    if not isinstance(sources, list):
        raise ValueError("research_sources must be a list")

    output = Path(output_path) if output_path else root / "production-review-packet.json"
    if output.resolve() != (root / "production-review-packet.json").resolve():
        raise ValueError("production review packet must stay inside the review bundle")
    if output.exists():
        raise ValueError("production review packet already exists")

    record = {
        "schema_version": 1,
        "packet_type": "caption_short_production_review",
        "candidate_id": verification["candidate_id"],
        "title": candidate.get("title"),
        "content_type": lane,
        "candidate_sha256": verification["candidate_sha256"],
        "video_sha256": verification["video_sha256"],
        "captions_sha256": verification["captions_sha256"],
        "independent_reviewer_id": verification["reviewer_id"],
        "independent_review_status": verification["status"],
        "independent_reviewed_at": _json(root / "review-decision.json")["record"]["reviewed_at"],
        "duration_seconds": verification["duration_seconds"],
        "caption_duration_profile": verification["caption_duration_profile"],
        "caption_count": verification["caption_count"],
        "research_source_count": len(sources),
        "research_sources": sources,
        "source_alignment": source_alignment_manifest(candidate),
        "editorial_review": {
            "status": "pending",
            "required": True,
            "checks": {
                "content_accuracy": "pending",
                "claim_and_source_verification": (
                    "pending" if lane in SOURCED_FACTUAL_LANES else "not_applicable"
                ),
                "title_and_description": "pending",
                "audience_and_policy_suitability": "pending",
                "audio_and_caption_readability": "pending",
                "rights_and_originality": "pending",
            },
        },
        "production_approval": False,
        "production_ready": False,
        "publisher_eligible": False,
        "published": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "next_action": "independent_editorial_review_required",
    }
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(record, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    digest = hashlib.sha256(_canonical(record)).hexdigest()
    return {
        "status": "editorial_review_packet_created",
        "candidate_id": record["candidate_id"],
        "packet_sha256": digest,
        "editorial_review_pending": True,
        "production_approval": False,
        "production_ready": False,
        "publisher_eligible": False,
        "published": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--trusted-public-key", required=True)
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    key = Path(args.trusted_public_key).read_text(encoding="ascii").strip()
    result = build_production_review_packet(args.bundle, key, args.output)
    print("ASTRA_CAPTION_EDITORIAL_PACKET=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
