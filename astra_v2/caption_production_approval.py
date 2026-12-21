"""Offline fourth-person production approval for caption-only Shorts.

The signed approval binds the exact reviewed candidate, MP4, captions, editorial
packet, admission receipt, adapter preview and independent QA record. It is a
production decision receipt only: it does not promote, enqueue, or publish.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from astra_v2.caption_handoff_contract import _canonical, _json, _sha256, verify_review_bundle
from astra_v2.caption_editorial_signoff import verify_caption_editorial_approval
from astra_v2.caption_scene_coverage import scene_caption_mapping_complete
from astra_v2.warehouse_qa_evidence import (
    qa_evidence_digest, verify_qa_claim, verify_signed_qa_registry,
)


def _load_private_key(private_key_path, trusted_public_key_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    secret = Path(private_key_path)
    if not secret.is_file() or not 0 < secret.stat().st_size <= 16384:
        raise ValueError("production_private_key_unavailable")
    if os.name == "posix" and stat.S_IMODE(secret.stat().st_mode) & 0o077:
        raise ValueError("production_private_key_permissions_not_private")
    loaded = serialization.load_pem_private_key(secret.read_bytes(), password=None)
    if not isinstance(loaded, Ed25519PrivateKey):
        raise ValueError("production_key_must_be_ed25519")
    public_b64 = Path(trusted_public_key_path).read_text(encoding="ascii").strip()
    raw = base64.b64decode(public_b64, validate=True)
    derived = loaded.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    if len(raw) != 32 or raw != derived:
        raise ValueError("production_key_not_trusted")
    return loaded, public_b64


def _external_registry(path, bundle_root):
    registry = Path(path)
    if (not registry.is_file() or registry.is_symlink()
            or registry.stat().st_size > 4 * 1024 * 1024):
        raise ValueError("trusted_qa_registry_missing_or_invalid")
    try:
        registry.resolve().relative_to(bundle_root.resolve())
    except ValueError:
        pass
    else:
        raise ValueError("trusted_qa_registry_must_be_outside_bundle")
    return registry


def _caption_qa_summary(review: dict, candidate: dict | None = None,
                        sidecar: dict | None = None, qa_record: dict | None = None) -> dict:
    """Project whole-video QA and independently attested source-scene text coverage."""
    summary = {
        "status": "pass",
        "burned_in": review.get("burned_in_caption_evidence") is True,
        "coverage_scope": "whole_video_caption_track",
        "caption_coverage_complete": review.get("caption_coverage_complete") is True,
        "caption_phrases": review.get("caption_count"),
        "covered_words": review.get("captioned_words"),
        "failures": [],
        "evidence": "signed_caption_sidecar_plus_independent_full_video_and_av_qa",
    }
    if isinstance(candidate, dict) and isinstance(sidecar, dict):
        scenes = candidate.get("performance_scenes")
        scene_count = sum(
            1 for scene in scenes if isinstance(scene, dict)
            and " ".join(str(scene.get("speech") or scene.get("narration") or "").split())
        ) if isinstance(scenes, list) else 0
        summary["scene_coverage_complete"] = (
            scene_caption_mapping_complete(candidate, sidecar)
            and isinstance(qa_record, dict)
            and qa_record.get("scene_coverage_complete") is True
            and type(qa_record.get("scene_count")) is int
            and qa_record.get("scene_count") == scene_count
        )
        summary["scene_coverage_scope"] = "source_scene_text_mapping_only"
        summary["scene_count"] = scene_count
    if (summary["burned_in"] is not True
            or summary["caption_coverage_complete"] is not True
            or type(summary["caption_phrases"]) is not int
            or summary["caption_phrases"] < 1
            or type(summary["covered_words"]) is not int
            or summary["covered_words"] < 1):
        raise ValueError("caption_render_qa_not_verified")
    return summary


def sign_caption_production_approval(
    *, bundle_dir, independent_public_key, editorial_public_key,
    qa_registry_path, qa_public_key, production_private_key, production_public_key,
    production_reviewer_id, checklist, output_path=None,
):
    root = Path(bundle_dir)
    if not isinstance(production_reviewer_id, str) or not re.fullmatch(
            r"[A-Za-z0-9_.-]{3,100}", production_reviewer_id):
        raise ValueError("invalid_production_reviewer_identity")
    review = verify_review_bundle(root, independent_public_key)
    editorial_result = verify_caption_editorial_approval(
        root, independent_public_key, editorial_public_key)
    if editorial_result.get("verified") is not True:
        raise ValueError("signed_editorial_approval_not_verified")

    candidate = _json(root / "candidate.json")
    packet = _json(root / "production-review-packet.json")
    editorial_doc = _json(root / "editorial-decision.json")
    editorial = editorial_doc["record"]
    receipt_path = root / "caption-admission-receipt.json"
    receipt = _json(receipt_path)
    preview_path = root / "caption-adapter-preview.json"
    preview = _json(preview_path)
    video_path = root / "rayvan-short.mp4"
    captions_path = root / "rayvan-short.captions.json"

    if (candidate.get("content_id") != review["candidate_id"]
            or candidate.get("approved") is not False
            or candidate.get("production_ready") is not False
            or candidate.get("published") is not False):
        raise ValueError("candidate_identity_or_flags_invalid")
    if (packet.get("packet_type") != "caption_short_production_review"
            or packet.get("production_approval") is not False
            or packet.get("production_ready") is not False
            or packet.get("publisher_eligible") is not False):
        raise ValueError("production_review_packet_invalid")
    if (receipt.get("schema") != "astra.caption.admission.v1"
            or receipt.get("admission_status") != "eligible_for_production_adapter_review"):
        raise ValueError("caption_admission_receipt_invalid")
    if any(receipt.get(k) is not False for k in (
            "production_approved", "production_ready", "publisher_eligible",
            "published", "queue_written")):
        raise ValueError("admission_receipt_must_remain_non_publishable")
    duration_profile = review["caption_duration_profile"]
    if (packet.get("caption_duration_profile") != duration_profile
            or receipt.get("caption_duration_profile") != duration_profile
            or preview.get("caption_duration_profile") != duration_profile):
        raise ValueError("caption_production_duration_profile_mismatch")
    if (preview.get("schema") != "astra.caption.adapter_preview.v1"
            or preview.get("candidate_id") != review["candidate_id"]
            or preview.get("candidate_sha256") != review["candidate_sha256"]
            or preview.get("video_sha256") != review["video_sha256"]
            or preview.get("captions_sha256") != review["captions_sha256"]):
        raise ValueError("caption_adapter_preview_evidence_mismatch")
    if any(preview.get(k) is not False for k in (
            "production_approved", "production_ready", "publisher_eligible",
            "queue_written", "published")):
        raise ValueError("adapter_preview_must_remain_non_publishable")

    expected_receipt = {
        "candidate_id": review["candidate_id"],
        "candidate_sha256": review["candidate_sha256"],
        "video_sha256": review["video_sha256"],
        "captions_sha256": review["captions_sha256"],
        "caption_duration_profile": duration_profile,
        "editorial_packet_sha256": hashlib.sha256(_canonical(packet)).hexdigest(),
        "editorial_approval_digest": hashlib.sha256(_canonical(editorial)).hexdigest(),
        "editorial_decision_sha256": hashlib.sha256(_canonical(editorial_doc)).hexdigest(),
        "independent_video_reviewer": review["reviewer_id"],
        "editorial_reviewer": editorial["editorial_reviewer_id"],
    }
    if any(receipt.get(k) != v for k, v in expected_receipt.items()):
        raise ValueError("caption_admission_receipt_evidence_mismatch")

    qa_registry = _external_registry(qa_registry_path, root)
    qa_data = verify_signed_qa_registry(qa_registry, qa_public_key)
    matching = [x for x in qa_data["reviews"]
                if isinstance(x, dict) and x.get("content_id") == review["candidate_id"]]
    if len(matching) != 1:
        raise ValueError("caption_av_qa_review_missing_or_ambiguous")
    qa_record = matching[0]
    qa_reviewer = qa_record.get("reviewer")
    if not isinstance(qa_reviewer, str) or not qa_reviewer.strip():
        raise ValueError("caption_av_qa_reviewer_identity_missing")
    identities = [
        review["reviewer_id"].strip().casefold(),
        editorial["editorial_reviewer_id"].strip().casefold(),
        qa_reviewer.strip().casefold(),
    ]
    if len(set(identities)) != 3:
        raise ValueError("reviewer_roles_must_be_independent")
    if production_reviewer_id.strip().casefold() in set(identities):
        raise ValueError("production_reviewer_must_be_independent")
    qa_digest = qa_evidence_digest(qa_record)
    if receipt.get("av_qa_digest") != qa_digest or preview.get("qa_digest") != qa_digest:
        raise ValueError("caption_qa_digest_mismatch")
    verify_qa_claim(
        {"content_id": review["candidate_id"],
         "approval_digest": hashlib.sha256(_canonical(editorial)).hexdigest(),
         "qa_digest": qa_digest},
        {"content_id": review["candidate_id"], "format": "short",
         "sha256": review["video_sha256"]},
        video_path, qa_registry, trusted_public_key_b64=qa_public_key,
    )

    required_checks = {
        "candidate_and_metadata_rechecked",
        "video_and_caption_render_rechecked",
        "facts_sources_and_rights_rechecked",
        "audience_policy_and_brand_suitability_rechecked",
        "duplicate_and_publication_history_reviewed",
        "upload_limits_and_schedule_reviewed",
    }
    if not isinstance(checklist, dict) or set(checklist) != required_checks:
        raise ValueError("production_checklist_schema_invalid")
    if any(checklist.get(k) is not True for k in required_checks):
        raise ValueError("production_checklist_incomplete")

    private, public_b64 = _load_private_key(
        production_private_key, production_public_key)
    record = {
        "schema_version": 1,
        "decision": "approve_for_production_integration",
        "candidate_id": review["candidate_id"],
        "candidate_sha256": review["candidate_sha256"],
        "video_sha256": review["video_sha256"],
        "captions_sha256": review["captions_sha256"],
        "caption_duration_profile": duration_profile,
        "production_review_packet_sha256": _sha256(root / "production-review-packet.json"),
        "editorial_decision_sha256": _sha256(root / "editorial-decision.json"),
        "admission_receipt_sha256": _sha256(receipt_path),
        "adapter_preview_sha256": _sha256(preview_path),
        "qa_digest": qa_digest,
        "video_reviewer_id": review["reviewer_id"],
        "editorial_reviewer_id": editorial["editorial_reviewer_id"],
        "av_qa_reviewer_id": qa_reviewer.strip(),
        "production_reviewer_id": production_reviewer_id,
        "approved_at": datetime.now(timezone.utc).isoformat(),
        "complete_production_review": True,
        "checklist": checklist,
    }
    signed = {"record": record, "signature_ed25519": base64.b64encode(
        private.sign(_canonical(record))).decode("ascii")}
    output = Path(output_path) if output_path else root / "production-approval.json"
    if output.resolve() != (root / "production-approval.json").resolve():
        raise ValueError("production_approval_must_stay_inside_bundle")
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(signed, sort_keys=True, indent=2) + "\n")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {
        "status": "production_approval_signed_for_integration_review",
        "candidate_id": review["candidate_id"],
        "production_reviewer_id": production_reviewer_id,
        "signature_created": True,
        "production_approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
        "next_action": "separate_publisher_integration_and_authorized_release_required",
    }



def verify_caption_production_approval(
    *, bundle_dir, independent_public_key, editorial_public_key,
    qa_registry_path, qa_public_key, production_public_key,
):
    """Verify the fourth-person receipt against current bundle bytes and trusted keys."""
    from datetime import datetime
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    root = Path(bundle_dir)
    review = verify_review_bundle(root, independent_public_key)
    editorial_result = verify_caption_editorial_approval(
        root, independent_public_key, editorial_public_key)
    if editorial_result.get("verified") is not True:
        raise ValueError("signed_editorial_approval_not_verified")
    candidate = _json(root / "candidate.json")
    packet = _json(root / "production-review-packet.json")
    editorial_doc = _json(root / "editorial-decision.json")
    editorial = editorial_doc["record"]
    receipt_path = root / "caption-admission-receipt.json"
    receipt = _json(receipt_path)
    preview_path = root / "caption-adapter-preview.json"
    preview = _json(preview_path)
    duration_profile = review["caption_duration_profile"]
    if (packet.get("caption_duration_profile") != duration_profile
            or receipt.get("caption_duration_profile") != duration_profile
            or preview.get("caption_duration_profile") != duration_profile):
        raise ValueError("caption_production_duration_profile_mismatch")
    if (candidate.get("content_id") != review["candidate_id"]
            or candidate.get("production_ready") is not False
            or candidate.get("published") is not False
            or packet.get("production_approval") is not False
            or packet.get("production_ready") is not False):
        raise ValueError("caption_source_bundle_must_remain_unpromoted")
    if (receipt.get("schema") != "astra.caption.admission.v1"
            or receipt.get("admission_status") != "eligible_for_production_adapter_review"
            or any(receipt.get(k) is not False for k in (
                "production_approved", "production_ready", "publisher_eligible",
                "published", "queue_written"))):
        raise ValueError("caption_admission_receipt_invalid")
    if (preview.get("schema") != "astra.caption.adapter_preview.v1"
            or preview.get("candidate_id") != review["candidate_id"]
            or preview.get("candidate_sha256") != review["candidate_sha256"]
            or preview.get("video_sha256") != review["video_sha256"]
            or preview.get("captions_sha256") != review["captions_sha256"]
            or any(preview.get(k) is not False for k in (
                "production_approved", "production_ready", "publisher_eligible",
                "queue_written", "published"))):
        raise ValueError("caption_adapter_preview_invalid")

    qa_registry = _external_registry(qa_registry_path, root)
    qa_data = verify_signed_qa_registry(qa_registry, qa_public_key)
    matches = [x for x in qa_data["reviews"]
               if isinstance(x, dict) and x.get("content_id") == review["candidate_id"]]
    if len(matches) != 1:
        raise ValueError("caption_av_qa_review_missing_or_ambiguous")
    qa_record = matches[0]
    qa_reviewer = qa_record.get("reviewer")
    if not isinstance(qa_reviewer, str) or not qa_reviewer.strip():
        raise ValueError("caption_av_qa_reviewer_identity_missing")
    qa_digest = qa_evidence_digest(qa_record)
    if receipt.get("av_qa_digest") != qa_digest or preview.get("qa_digest") != qa_digest:
        raise ValueError("caption_qa_digest_mismatch")
    verify_qa_claim(
        {"content_id": review["candidate_id"],
         "approval_digest": hashlib.sha256(_canonical(editorial)).hexdigest(),
         "qa_digest": qa_digest},
        {"content_id": review["candidate_id"], "format": "short",
         "sha256": review["video_sha256"]},
        root / "rayvan-short.mp4", qa_registry, trusted_public_key_b64=qa_public_key,
    )

    document = _json(root / "production-approval.json")
    if not isinstance(document, dict) or set(document) != {"record", "signature_ed25519"}:
        raise ValueError("production_approval_document_schema_invalid")
    record = document["record"]
    required = {
        "schema_version", "decision", "candidate_id", "candidate_sha256",
        "video_sha256", "captions_sha256", "caption_duration_profile", "production_review_packet_sha256",
        "editorial_decision_sha256", "admission_receipt_sha256",
        "adapter_preview_sha256", "qa_digest", "video_reviewer_id",
        "editorial_reviewer_id", "av_qa_reviewer_id", "production_reviewer_id",
        "approved_at", "complete_production_review", "checklist",
    }
    if not isinstance(record, dict) or set(record) != required:
        raise ValueError("production_approval_record_schema_invalid")
    if (record.get("schema_version") != 1 or type(record.get("schema_version")) is not int
            or record.get("decision") != "approve_for_production_integration"
            or record.get("complete_production_review") is not True):
        raise ValueError("production_approval_decision_invalid")
    try:
        parsed = datetime.fromisoformat(record["approved_at"].replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("production_approval_timezone_required")
    except (AttributeError, ValueError, OverflowError) as exc:
        raise ValueError("production_approval_timestamp_invalid") from exc
    expected = {
        "candidate_id": review["candidate_id"],
        "candidate_sha256": review["candidate_sha256"],
        "video_sha256": review["video_sha256"],
        "captions_sha256": review["captions_sha256"],
        "caption_duration_profile": duration_profile,
        "production_review_packet_sha256": _sha256(root / "production-review-packet.json"),
        "editorial_decision_sha256": _sha256(root / "editorial-decision.json"),
        "admission_receipt_sha256": _sha256(receipt_path),
        "adapter_preview_sha256": _sha256(preview_path),
        "qa_digest": qa_digest,
        "video_reviewer_id": review["reviewer_id"],
        "editorial_reviewer_id": editorial["editorial_reviewer_id"],
        "av_qa_reviewer_id": qa_reviewer.strip(),
    }
    if any(record.get(k) != v for k, v in expected.items()):
        raise ValueError("production_approval_evidence_hash_mismatch")
    identities = [
        record["video_reviewer_id"].strip().casefold(),
        record["editorial_reviewer_id"].strip().casefold(),
        record["av_qa_reviewer_id"].strip().casefold(),
        record["production_reviewer_id"].strip().casefold(),
    ]
    if len(set(identities)) != 4:
        raise ValueError("production_reviewer_roles_not_independent")
    checks = {
        "candidate_and_metadata_rechecked",
        "video_and_caption_render_rechecked",
        "facts_sources_and_rights_rechecked",
        "audience_policy_and_brand_suitability_rechecked",
        "duplicate_and_publication_history_reviewed",
        "upload_limits_and_schedule_reviewed",
    }
    if (not isinstance(record.get("checklist"), dict)
            or set(record["checklist"]) != checks
            or any(value is not True for value in record["checklist"].values())):
        raise ValueError("production_approval_checklist_invalid")
    try:
        raw_key = base64.b64decode(production_public_key, validate=True)
        signature = base64.b64decode(document["signature_ed25519"], validate=True)
        if len(raw_key) != 32 or len(signature) != 64:
            raise ValueError("production_signature_length_invalid")
        Ed25519PublicKey.from_public_bytes(raw_key).verify(signature, _canonical(record))
    except (ValueError, TypeError, InvalidSignature) as exc:
        raise ValueError("production_approval_signature_invalid") from exc
    sidecar = _json(root / "rayvan-short.captions.json")
    caption_qa = _caption_qa_summary(review, candidate, sidecar, qa_record)

    return {
        "status": "production_approval_signature_verified_for_integration_review",
        "verified": True,
        "candidate_id": review["candidate_id"],
        "candidate_sha256": review["candidate_sha256"],
        "video_sha256": review["video_sha256"],
        "captions_sha256": review["captions_sha256"],
        "caption_duration_profile": duration_profile,
        "caption_qa": caption_qa,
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
    parser.add_argument("--qa-public-key", required=True, help="Out-of-band trusted audiovisual QA Ed25519 public key (base64)")
    parser.add_argument("--production-private-key", required=True)
    parser.add_argument("--production-public-key", required=True)
    parser.add_argument("--production-reviewer-id", required=True)
    parser.add_argument("--checklist", required=True)
    args = parser.parse_args(argv)
    result = sign_caption_production_approval(
        bundle_dir=args.bundle,
        independent_public_key=Path(args.independent_public_key).read_text().strip(),
        editorial_public_key=Path(args.editorial_public_key).read_text().strip(),
        qa_registry_path=args.qa_registry,
        qa_public_key=Path(args.qa_public_key).read_text(encoding="ascii").strip(),
        production_private_key=args.production_private_key,
        production_public_key=args.production_public_key,
        production_reviewer_id=args.production_reviewer_id,
        checklist=_json(Path(args.checklist)),
    )
    print("ASTRA_CAPTION_PRODUCTION_APPROVAL=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
