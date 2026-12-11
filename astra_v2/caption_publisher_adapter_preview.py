"""Create a non-publishable preview for the future caption Shorts publisher adapter.

This is deliberately not a publisher candidate and cannot enter the production
queue. It rechecks the signed video/editorial evidence and trusted QA registry,
then records the exact mapping and remaining human/engineering blockers.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from astra_v2.caption_handoff_contract import _canonical, _json, verify_review_bundle
from astra_v2.caption_editorial_signoff import verify_caption_editorial_approval
from astra_v2.warehouse_qa_evidence import qa_evidence_digest, verify_qa_claim


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_caption_adapter_preview(
    bundle_dir: str | Path,
    independent_public_key_b64: str,
    editorial_public_key_b64: str,
    qa_registry_path: str | Path,
    output_path: str | Path | None = None,
) -> dict:
    root = Path(bundle_dir)
    review = verify_review_bundle(root, independent_public_key_b64)
    editorial_result = verify_caption_editorial_approval(
        root, independent_public_key_b64, editorial_public_key_b64
    )
    if editorial_result.get("verified") is not True:
        raise ValueError("caption_editorial_signature_not_verified")

    receipt_path = root / "caption-admission-receipt.json"
    receipt = _json(receipt_path)
    candidate = _json(root / "candidate.json")
    caption_qa = review.get("caption_qa")
    if (not isinstance(caption_qa, dict)
            or caption_qa.get("status") != "pass"
            or caption_qa.get("burned_in") is not True
            or caption_qa.get("scene_count") != caption_qa.get("covered_scenes")
            or int(caption_qa.get("covered_words") or 0) < 1):
        raise ValueError("caption_render_qa_not_verified")
    packet = _json(root / "production-review-packet.json")
    editorial_document = _json(root / "editorial-decision.json")
    editorial = editorial_document["record"]
    editorial_reviewer = editorial.get("editorial_reviewer_id")
    if (not isinstance(editorial_reviewer, str) or not editorial_reviewer.strip()
            or editorial_reviewer.strip().casefold() == review["reviewer_id"].strip().casefold()):
        raise ValueError("caption_editorial_reviewer_must_be_independent")
    candidate_id = review["candidate_id"]
    if receipt.get("schema") != "astra.caption.admission.v1":
        raise ValueError("caption_admission_receipt_schema_invalid")
    if candidate.get("content_id") != candidate_id or not isinstance(candidate.get("title"), str) or not candidate["title"].strip():
        raise ValueError("caption_candidate_identity_or_title_invalid")
    if not isinstance(candidate.get("content_type"), str) or not candidate["content_type"].strip():
        raise ValueError("caption_candidate_lane_invalid")
    expected = {
        "schema": "astra.caption.admission.v1",
        "candidate_id": candidate_id,
        "candidate_sha256": review["candidate_sha256"],
        "video_sha256": review["video_sha256"],
        "captions_sha256": review["captions_sha256"],
        "editorial_packet_sha256": hashlib.sha256(_canonical(packet)).hexdigest(),
        "editorial_approval_digest": hashlib.sha256(_canonical(editorial)).hexdigest(),
        "editorial_decision_sha256": hashlib.sha256(_canonical(editorial_document)).hexdigest(),
        "independent_video_reviewer": review["reviewer_id"],
        "editorial_reviewer": editorial["editorial_reviewer_id"],
    }
    if any(receipt.get(key) != value for key, value in expected.items()):
        raise ValueError("caption_admission_receipt_evidence_mismatch")
    for flag in ("production_approved", "production_ready", "publisher_eligible",
                 "published", "queue_written"):
        if receipt.get(flag) is not False:
            raise ValueError("caption_admission_receipt_must_remain_non_publishable")
    if receipt.get("admission_status") != "eligible_for_production_adapter_review":
        raise ValueError("caption_admission_status_invalid")
    if (candidate.get("approved") is not False
            or candidate.get("production_ready") is not False
            or candidate.get("published") is not False
            or packet.get("production_approval") is not False
            or packet.get("production_ready") is not False
            or packet.get("publisher_eligible") is not False):
        raise ValueError("caption_source_bundle_must_remain_unapproved")

    qa_registry = Path(qa_registry_path)
    if not qa_registry.is_file() or qa_registry.is_symlink() or qa_registry.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("trusted_qa_registry_missing_or_invalid")
    try:
        qa_registry.resolve().relative_to(root.resolve())
    except ValueError:
        pass
    else:
        raise ValueError("trusted_qa_registry_must_be_outside_bundle")
    qa_data = _json(qa_registry)
    if qa_data.get("schema") != "astra.qa.registry.v1" or not isinstance(qa_data.get("reviews"), list):
        raise ValueError("caption_qa_registry_invalid")
    matches = [item for item in qa_data["reviews"]
               if isinstance(item, dict) and item.get("content_id") == candidate_id]
    if len(matches) != 1:
        raise ValueError("caption_av_qa_review_missing_or_ambiguous")
    qa_record = matches[0]
    qa_reviewer = qa_record.get("reviewer")
    if not isinstance(qa_reviewer, str) or not qa_reviewer.strip():
        raise ValueError("caption_av_qa_reviewer_identity_missing")
    identities = {
        str(review["reviewer_id"]).strip().casefold(),
        str(editorial["editorial_reviewer_id"]).strip().casefold(),
    }
    if qa_reviewer.strip().casefold() in identities:
        raise ValueError("caption_av_qa_reviewer_must_be_independent")
    qa_digest = qa_evidence_digest(qa_record)
    approval_digest = hashlib.sha256(_canonical(editorial)).hexdigest()
    verify_qa_claim(
        {"content_id": candidate_id, "approval_digest": approval_digest,
         "qa_digest": qa_digest},
        {"content_id": candidate_id, "format": "short",
         "sha256": review["video_sha256"]},
        root / "rayvan-short.mp4", qa_registry,
    )
    if receipt.get("av_qa_digest") != qa_digest:
        raise ValueError("caption_admission_qa_digest_mismatch")

    output = Path(output_path) if output_path else root / "caption-adapter-preview.json"
    if output.resolve() != (root / "caption-adapter-preview.json").resolve():
        raise ValueError("caption adapter preview must stay inside the review bundle")
    record = {
        "schema": "astra.caption.adapter_preview.v1",
        "candidate_id": candidate_id,
        "title": candidate.get("title"),
        "content_lane": candidate.get("content_type"),
        "target_format": "short",
        "target_renderer": "caption_only",
        "candidate_sha256": review["candidate_sha256"],
        "video_sha256": review["video_sha256"],
        "captions_sha256": review["captions_sha256"],
        "admission_receipt_sha256": _sha256(receipt_path),
        "qa_digest": qa_digest,
        "caption_qa": caption_qa,
        "av_qa_reviewer": qa_reviewer.strip(),
        "proposed_field_mapping": {
            "content_id": candidate_id,
            "title": candidate.get("title"),
            "format": "short",
            "renderer": "caption_only",
            "caption_sidecar": "rayvan-short.captions.json",
            "media": "rayvan-short.mp4",
            "caption_qa": caption_qa,
        },
        "blockers": [
            "separate_explicit_production_approval_required",
            "publisher_candidate_schema_and_renderer_contract_not_integrated",
            "production_queue_allowlist_and_duplicate_history_integration_not_authorized",
        ],
        "production_approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
        "next_action": "human_production_approval_and_separate_publisher_integration_review",
    }
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(record, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {
        "status": "adapter_preview_created_not_publishable",
        "candidate_id": candidate_id,
        "signed_video_review_verified": True,
        "signed_editorial_review_verified": True,
        "av_qa_verified": True,
        "production_approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--independent-public-key", required=True)
    parser.add_argument("--editorial-public-key", required=True)
    parser.add_argument("--qa-registry", required=True)
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    result = build_caption_adapter_preview(
        args.bundle,
        Path(args.independent_public_key).read_text(encoding="ascii").strip(),
        Path(args.editorial_public_key).read_text(encoding="ascii").strip(),
        args.qa_registry,
        args.output,
    )
    print("ASTRA_CAPTION_ADAPTER_PREVIEW=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
