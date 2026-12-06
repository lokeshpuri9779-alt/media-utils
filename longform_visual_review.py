"""Fail-closed scene-by-scene visual review contract for long-form renders.

This module does not infer semantic accuracy from filenames, tags, or cut
frequency. A human reviewer must explicitly attest each scene.
"""
from __future__ import annotations

from typing import Any
import hashlib
import json
from pathlib import Path
import re
import shutil
import zipfile


def build_review_template(render_report: dict[str, Any]) -> dict[str, Any]:
    """Create a review template from the renderer's ordered scene list."""
    scenes = render_report.get("scenes") or []
    items = []
    for index, scene in enumerate(scenes, start=1):
        scene_id = str(scene.get("scene_id") or scene.get("id") or f"scene-{index:03d}")
        items.append({
            "scene_id": scene_id,
            "scene_number": index,
            "start": scene.get("start"),
            "end": scene.get("end"),
            "narration": str(scene.get("speech") or scene.get("narration") or ""),
            "visual_description": str(scene.get("visual_description") or scene.get("visual") or ""),
            "reviewed": False,
            "depicts_narration": None,
            "reviewer": "",
            "notes": "",
        })
    return {
        "schema_version": 1,
        "status": "pending_review",
        "content_id": str(render_report.get("content_id") or ""),
        "render_sha256": str(render_report.get("render_sha256") or ""),
        "scene_count": len(items),
        "semantic_quality": "not_human_verified",
        "approved_for_publication": False,
        "scenes": items,
    }


def validate_visual_review(render_report: dict[str, Any], review: dict[str, Any] | None) -> dict[str, Any]:
    """Require an explicit, complete, positive human review for every scene."""
    expected = render_report.get("scenes") or []
    failures: list[str] = []
    if not isinstance(review, dict):
        return {
            "pass": False,
            "status": "missing_review",
            "reviewed_scene_count": 0,
            "expected_scene_count": len(expected),
            "failures": ["scene-by-scene visual review is missing"],
        }

    if review.get("schema_version") != 1:
        failures.append("unsupported visual review schema version")
    if review.get("content_id") != str(render_report.get("content_id") or ""):
        failures.append("visual review content_id does not match render")
    expected_hash = str(render_report.get("render_sha256") or "").strip().lower()
    review_hash = str(review.get("render_sha256") or "").strip().lower()
    if not expected_hash or len(expected_hash) != 64:
        failures.append("render report is missing a valid SHA-256 fingerprint")
    if review_hash != expected_hash:
        failures.append("visual review SHA-256 fingerprint does not match render")
    reviewed = review.get("scenes")
    if not isinstance(reviewed, list):
        reviewed = []
        failures.append("visual review scenes must be a list")

    expected_ids = [
        str(scene.get("scene_id") or scene.get("id") or f"scene-{i:03d}")
        for i, scene in enumerate(expected, start=1)
    ]
    reviewed_ids = [str(item.get("scene_id") or "") for item in reviewed if isinstance(item, dict)]
    if review.get("scene_count") != len(expected_ids):
        failures.append("visual review scene_count does not match original render")
    if len(set(expected_ids)) != len(expected_ids):
        failures.append("render report contains duplicate scene identifiers")
    if len(reviewed_ids) != len(expected_ids) or len(set(reviewed_ids)) != len(reviewed_ids) or set(reviewed_ids) != set(expected_ids):
        failures.append("visual review must contain exactly one entry for every rendered scene")
    elif reviewed_ids != expected_ids:
        failures.append("visual review scene order does not match original render")

    by_id = {
        str(item.get("scene_id") or ""): item
        for item in reviewed
        if isinstance(item, dict)
    }
    expected_by_id = {
        str(scene.get("scene_id") or scene.get("id") or f"scene-{i:03d}"): (i, scene)
        for i, scene in enumerate(expected, start=1)
    }
    approved_count = 0
    for scene_id in expected_ids:
        item = by_id.get(scene_id)
        if not item:
            continue
        index, source_scene = expected_by_id[scene_id]
        expected_fields = {
            "scene_number": index,
            "start": source_scene.get("start"),
            "end": source_scene.get("end"),
            "narration": str(source_scene.get("speech") or source_scene.get("narration") or ""),
            "visual_description": str(source_scene.get("visual_description") or source_scene.get("visual") or ""),
        }
        for field, expected_value in expected_fields.items():
            if item.get(field) != expected_value:
                failures.append(f"{scene_id}: original {field} was modified")
        if item.get("reviewed") is not True:
            failures.append(f"{scene_id}: not marked reviewed")
            continue
        if item.get("depicts_narration") is not True:
            failures.append(f"{scene_id}: visual does not affirmatively depict narration")
            continue
        if not str(item.get("reviewer") or "").strip():
            failures.append(f"{scene_id}: reviewer identity is missing")
            continue
        approved_count += 1

    if review.get("status") != "approved":
        failures.append("visual review status is not approved")
    if review.get("approved_for_publication") is not True:
        failures.append("visual review is not approved for publication")

    passed = not failures and approved_count == len(expected_ids) and bool(expected_ids)
    return {
        "pass": passed,
        "status": "approved" if passed else "rejected_or_incomplete",
        "reviewed_scene_count": approved_count,
        "expected_scene_count": len(expected_ids),
        "failures": failures,
    }


def validate_review_packet(packet_dir: str | Path, review: dict[str, Any] | None) -> dict[str, Any]:
    """Validate a completed review against the packet's original scene report and actual video bytes."""
    packet = Path(packet_dir)
    report_path = packet / "render-report.json"
    if not report_path.is_file():
        return {"pass": False, "status": "missing_render_report",
                "failures": ["original render report is missing"]}
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {"pass": False, "status": "invalid_render_report",
                "failures": ["original render report is unreadable"]}
    render_name = str(report.get("render_file") or "")
    if not render_name or Path(render_name).name != render_name:
        return {"pass": False, "status": "invalid_render_filename",
                "failures": ["render report contains an unsafe render filename"]}
    video = packet / render_name
    if not video.is_file() or video.stat().st_size <= 0:
        return {"pass": False, "status": "missing_render",
                "failures": ["reviewed render is missing or empty"]}
    digest = hashlib.sha256()
    with video.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    actual_hash = digest.hexdigest()
    expected_hash = str(report.get("render_sha256") or "").strip().lower()
    if actual_hash != expected_hash:
        return {"pass": False, "status": "render_hash_mismatch",
                "failures": ["actual video SHA-256 does not match original render report"]}
    result = validate_visual_review(report, review)
    result["render_sha256"] = actual_hash
    result["content_id"] = str(report.get("content_id") or "")
    return result


def write_review_packet(
    render_report: dict[str, Any],
    video_path: str | Path,
    output_dir: str | Path,
) -> dict[str, Any]:
    """Persist an immutable render copy and its pending scene-review manifest."""
    source = Path(video_path)
    if not source.is_file() or source.stat().st_size <= 0:
        raise ValueError("render video is missing or empty")
    content_id = str(render_report.get("content_id") or "").strip()
    if not content_id or not re.fullmatch(r"[A-Za-z0-9._-]{1,160}", content_id):
        raise ValueError("content_id is missing or contains unsafe path characters")

    packet = Path(output_dir) / content_id
    packet.mkdir(parents=True, exist_ok=False)
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    render_hash = digest.hexdigest()

    video_name = "render" + (source.suffix.lower() or ".mp4")
    copied_video = packet / video_name
    shutil.copy2(source, copied_video)
    copied_hash = hashlib.sha256(copied_video.read_bytes()).hexdigest()
    if copied_hash != render_hash:
        raise RuntimeError("persisted render fingerprint changed during packet creation")

    report = dict(render_report)
    report["render_sha256"] = render_hash
    report["render_file"] = video_name
    (packet / "render-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    review = build_review_template(report)
    review["render_file"] = video_name
    review["render_bytes"] = copied_video.stat().st_size
    manifest_path = packet / "visual-review.json"
    manifest_path.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "packet_dir": str(packet),
        "manifest_path": str(manifest_path),
        "render_path": str(copied_video),
        "render_sha256": render_hash,
        "approved_for_publication": False,
    }


def archive_review_packet(packet_dir: str | Path, archive_path: str | Path, include_render: bool = True) -> dict[str, Any]:
    """Create a portable CI artifact containing the pending review manifest and optionally its render."""
    packet = Path(packet_dir).resolve()
    manifest_path = packet / "visual-review.json"
    if not packet.is_dir() or not manifest_path.is_file():
        raise ValueError("review packet or visual-review.json is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    render_name = str(manifest.get("render_file") or "")
    if not render_name or Path(render_name).name != render_name:
        raise ValueError("review manifest contains an unsafe render filename")
    render_path = packet / render_name
    if not render_path.is_file() or render_path.stat().st_size <= 0:
        raise ValueError("review packet render is missing or empty")
    digest = hashlib.sha256()
    with render_path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != str(manifest.get("render_sha256") or ""):
        raise ValueError("review packet render fingerprint does not match manifest")
    if manifest.get("status") != "pending_review" or manifest.get("approved_for_publication") is not False:
        raise ValueError("only pending, non-approved review packets may be archived")
    destination = Path(archive_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    instructions = """ASTRA LONG-FORM VISUAL REVIEW

1. From the same Actions run, download astra-preloaded-<content_id> and play its video.mp4 from beginning to end. The review ZIP contains metadata only to avoid storing a second copy of the video.
2. Open visual-review.json and inspect every scene in order.
3. For each scene, set reviewed to true only after checking the matching video interval.
4. Set depicts_narration to true only when the actual image clearly depicts the spoken event or subject. If uncertain or mismatched, leave false.
5. Enter a reviewer identifier and concise notes for any mismatch.
6. Set top-level status to approved and approved_for_publication to true only when every scene passes.
7. Do not change content_id or render_sha256. Any video change requires a new review packet.
8. Use the numeric Actions run ID of the run that created this packet as source_run_id.
9. The source artifact name is astra-longform-visual-review-<source_run_id>-longform for the dedicated long-form workflow; use the exact artifact name shown in Actions.
10. On the main branch, open Actions > ASTRA Long-form Review Approval > Run workflow. Supply source_run_id, the exact source_artifact_name, and the completed visual-review.json contents as review_manifest.
11. Set every scene's reviewer field to your authenticated GitHub username. The workflow checks this against the actual workflow-dispatch actor.

This archive is a review handoff, not a publication authorization. Editing this JSON alone does not publish anything. The approval workflow independently validates the manifest against the original packet and stores a hash-bound receipt; the publisher rechecks that receipt before long-form selection.
"""
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(manifest_path, arcname="visual-review.json")
        archive.write(packet / "render-report.json", arcname="render-report.json")
        if include_render:
            archive.write(render_path, arcname=render_name)
        archive.writestr("REVIEW-INSTRUCTIONS.txt", instructions)
    return {
        "archive_path": str(destination),
        "render_sha256": digest.hexdigest(),
        "approved_for_publication": False,
    }
