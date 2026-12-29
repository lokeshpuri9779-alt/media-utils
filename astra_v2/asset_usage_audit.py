"""Per-shot evidence of actual asset-pack compositing in ASTRA Studio.

Records only frames that pass through the production compositor. A restored
inventory, selection plan, or successful Actions job alone is not evidence
that artwork was rendered. The receipt deliberately distinguishes those cases.
"""
from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import threading


_ACTIVE = ContextVar("astra_asset_pack_audit", default=None)


def begin(story, shot_count, *, plan=None):
    """Start a fresh candidate audit; do not reuse evidence across stories."""
    if os.getenv("ASTRA_ASSET_PACK_ENABLED") != "1" or os.getenv("ASTRA_ASSET_PACK_AUDIT") != "1":
        _ACTIVE.set(None)
        return False
    # Capture the exact authored storyboard and renderer shot plan at render
    # time. This is only a visual inspection aid, not a publication gate.
    review_source = None
    if os.getenv("ASTRA_VISUAL_REVIEW_SHEET") == "1":
        try:
            from astra_v2.story_visual_review_packet import snapshot
            from astra_v2.series_character_approval import (
                approved_character_reference_manifest, approved_wardrobe_reference_manifest
            )
            registry_path = Path("astra_v2/approved_series_characters.json")
            reference_manifest = approved_character_reference_manifest(
                story, registry_path=registry_path)
            wardrobe_manifest = approved_wardrobe_reference_manifest(
                story, registry_path=registry_path)
            review_source = snapshot(
                story, plan, character_reference_manifest=reference_manifest,
                wardrobe_reference_manifest=wardrobe_manifest,
                reference_root=Path.cwd())
        except (OSError, TypeError, ValueError, OverflowError):
            review_source = None
    _ACTIVE.set({
        "review_source": review_source,
        "content_id": str(story.get("content_id") or ""),
        "title": str(story.get("title") or ""),
        "shot_count": int(shot_count),
        "shots": {},
        # Frame workers share this lock through copied ContextVar contexts.
        "shots_lock": threading.Lock(),
    })
    return True


def observing(shot_number):
    state = _ACTIVE.get()
    if state is None or shot_number is None:
        return False
    number = int(shot_number)
    with state["shots_lock"]:
        return number not in state["shots"]


def observe(shot_number, analysis, status, identity, *, asset=None, before=None, after=None):
    """Record first actual compositor invocation of a shot, not a planned pick."""
    state = _ACTIVE.get()
    if state is None or shot_number is None:
        return
    number = int(shot_number)
    # Claim the first frame for this shot atomically. Parallel frames in the
    # same scene must not race to replace the receipt with duplicate evidence.
    with state["shots_lock"]:
        if number in state["shots"]:
            return
        state["shots"][number] = {"shot": number, "status": "recording"}
    decision = {
        "shot": number,
        "scene": analysis.get("scene"),
        "scene_source": analysis.get("source_field"),
        "matched_term": analysis.get("matched_term"),
        "identity_sha256": hashlib.sha256(str(identity).encode("utf-8")).hexdigest(),
        "status": status,
        "asset": None,
        "pixel_changed": False,
    }
    if asset is not None:
        decision["asset"] = {
            k: asset[k] for k in ("id", "path", "sha256", "decoded_rgb_sha256", "license", "source", "artist")
            if k in asset
        }
        if before is None or after is None:
            raise ValueError("rendered asset evidence requires both compositor frames")
        # Pixel-level evidence from the actual background-compositing operation.
        # This does not claim a decoded video comparison or full semantic fit.
        from PIL import ImageChops  # Only the frame-compositing path needs Pillow.
        changed = ImageChops.difference(before.convert("RGB"), after.convert("RGB")).getbbox() is not None
        decision["pixel_changed"] = changed
        decision["status"] = "composited" if changed else "selected_no_pixel_change"
    with state["shots_lock"]:
        state["shots"][number] = decision
    print("ASTRA_ASSET_SHOT_EVIDENCE=" + json.dumps(decision, sort_keys=True), flush=True)



def preflight_fiction_backgrounds(plan, *, genre):
    """Reject provably missing fiction backgrounds before costly media rendering.

    This is only a necessary asset-availability check, not compositor proof,
    semantic QA, editorial approval, or permission to publish. The original
    hash-bound post-encode compositor receipt remains mandatory.
    """
    if (genre != "fiction" or os.getenv("ASTRA_ASSET_PACK_ENABLED") != "1"
            or os.getenv("ASTRA_ASSET_PACK_AUDIT") != "1"):
        return None
    from astra_v2.visual_artifact_backdrop import analyze_story_scene
    from astra_v2.quality_asset_selector import select_assets

    root_name = os.getenv("ASTRA_ASSET_PACK_ROOT")
    root = Path(root_name) if root_name else None
    if root is None or not (root / "art" / "manifest.json").is_file():
        return {"status": "blocked", "reason": "verified_asset_pack_missing",
                "shot_count": len(plan), "missing_shots": [],
                "semantic_quality": "not_verified", "publication_approval": False}

    # Match the production compositor's scene/style filters and 50-item
    # candidate limit. Fingerprint decoded RGB pixels (not file hashes) so
    # byte-different re-encodings of the same artwork do not inflate diversity.
    from PIL import Image
    scene_inventory = {}
    missing = []
    for index, shot in enumerate(plan, 1):
        scene = analyze_story_scene(shot)["scene"]
        if scene is None:
            missing.append({"shot": index, "reason": "scene_unresolved"})
            continue
        if scene not in scene_inventory:
            selected_style = (
                os.getenv("ASTRA_ASSET_PACK_STYLE") if scene == "observatory" else None
            ) or ("graphic-novel-illustration" if scene == "observatory" else None)
            selector_args = {
                "kind": "background", "tags": (scene,),
                "video_format": "shorts", "limit": 50,
            }
            if selected_style is not None:
                selector_args["style"] = selected_style
            candidates = select_assets(root, **selector_args)
            if not candidates and selected_style is not None:
                selector_args.pop("style", None)
                candidates = select_assets(root, **selector_args)
            pixel_fingerprints = set()
            fingerprint_unknown = 0
            confirmed_pixel_duplicates = 0
            for candidate in candidates:
                try:
                    with Image.open(root / candidate["path"]) as artwork:
                        decoded = artwork.convert("RGB")
                        fingerprint = hashlib.sha256(
                            str(decoded.size).encode("ascii") + b"\0" + decoded.tobytes()
                        ).hexdigest()
                except (OSError, KeyError, TypeError, ValueError):
                    # Keep unknown candidates in capacity, but never call them
                    # distinct visual variants without decoded-pixel evidence.
                    fingerprint_unknown += 1
                    continue
                if fingerprint in pixel_fingerprints:
                    confirmed_pixel_duplicates += 1
                else:
                    pixel_fingerprints.add(fingerprint)
            scene_inventory[scene] = {
                "planned_shots": 0,
                "candidate_backgrounds": len(candidates),
                "unique_decoded_pixel_variants": len(pixel_fingerprints),
                "confirmed_pixel_duplicate_candidates": confirmed_pixel_duplicates,
                "candidate_pixel_fingerprints_unavailable": fingerprint_unknown,
            }
        scene_inventory[scene]["planned_shots"] += 1
        if not scene_inventory[scene]["candidate_backgrounds"]:
            missing.append({"shot": index, "reason": "no_matching_background",
                            "scene": scene})
    for scene, inventory in scene_inventory.items():
        demand = inventory["planned_shots"]
        capacity = inventory["candidate_backgrounds"]
        inventory["minimum_reuse_shots"] = max(0, demand - capacity)
        inventory["capacity_status"] = (
            "no_candidates" if capacity == 0 else
            "reuse_expected" if demand > capacity else
            "candidate_capacity_covers_demand"
        )
    return {"status": "blocked" if missing else "possible",
            "reason": "missing_backgrounds" if missing else "verified_matches_available",
            "shot_count": len(plan), "missing_shots": missing,
            "background_diversity_preflight": {
                "per_scene": dict(sorted(scene_inventory.items())),
                "interpretation": (
                    "Candidate-pool capacity only. It predicts minimum file reuse "
                    "when planned shots exceed eligible candidates; it does not "
                    "prove different depicted content, semantic fit, or approval."
                ),
            },
            "semantic_quality": "not_verified", "publication_approval": False}


def fiction_compositor_coverage_rejection(story, rendered):
    """Block audited fiction with unresolved backgrounds before upload.

    Pixel coverage is a necessary minimum, NOT semantic or editorial approval.
    Keep unaffected genres and installations without the optional audit unchanged.
    """
    if story.get("genre") != "fiction" or os.getenv("ASTRA_ASSET_PACK_AUDIT") != "1":
        return None
    receipt = rendered.get("asset_pack_usage") if isinstance(rendered, dict) else None
    if not isinstance(receipt, dict):
        return "fiction_asset_usage_evidence_missing"
    shots = receipt.get("shot_count")
    composited = receipt.get("composited_shots")
    if (type(shots) is not int or shots < 1 or
            type(composited) is not int or composited != shots):
        return "fiction_scene_background_coverage_incomplete"
    return None



def fiction_preload_coverage_rejection(candidate):
    """Reject old or unverifiable fiction preload artifacts before publisher reuse.

    A complete background receipt is necessary, not semantic approval.
    Current-events and installations without the explicit audit are unchanged.
    """
    if (candidate.get("genre") != "fiction"
            or candidate.get("format") != "short"
            or os.getenv("ASTRA_ASSET_PACK_AUDIT") != "1"):
        return None
    receipt = candidate.get("asset_pack_usage")
    rejection = fiction_compositor_coverage_rejection(candidate, {"asset_pack_usage": receipt})
    if rejection:
        return rejection
    digest = candidate.get("sha256")
    if (not isinstance(digest, str) or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest.lower())
            or receipt.get("video_sha256") != digest):
        return "fiction_asset_usage_video_hash_mismatch"
    statuses = receipt.get("statuses")
    if (receipt.get("asset_coverage_status") != "full"
            or not isinstance(statuses, dict)
            or statuses != {"composited": receipt["shot_count"]}):
        return "fiction_asset_usage_not_full"
    return None


def _visual_diversity_summary(shots):
    """Summarize exact file and decoded-pixel reuse; never infer visual semantics."""
    asset_rows = []
    pixel_rows = []
    shot_hashes = []
    shot_pixel_hashes = []
    for row in shots:
        asset = row.get("asset") if isinstance(row, dict) else None
        digest = asset.get("sha256") if isinstance(asset, dict) else None
        pixel_digest = asset.get("decoded_rgb_sha256") if isinstance(asset, dict) else None
        valid = (isinstance(digest, str) and len(digest) == 64
                 and all(char in "0123456789abcdef" for char in digest.lower()))
        pixel_valid = (isinstance(pixel_digest, str) and len(pixel_digest) == 64
                       and all(char in "0123456789abcdef" for char in pixel_digest.lower()))
        shot_hashes.append(digest.lower() if valid else None)
        shot_pixel_hashes.append(pixel_digest.lower() if pixel_valid else None)
        if valid:
            asset_rows.append((row, digest.lower()))
        if pixel_valid:
            pixel_rows.append((row, pixel_digest.lower()))
    unique_hashes = {digest for _, digest in asset_rows}
    unique_pixel_hashes = {digest for _, digest in pixel_rows}
    adjacent_repeats = sum(
        1 for index in range(1, len(shot_hashes))
        if shot_hashes[index] is not None and shot_hashes[index] == shot_hashes[index - 1]
    )
    adjacent_pixel_repeats = sum(
        1 for index in range(1, len(shot_pixel_hashes))
        if shot_pixel_hashes[index] is not None
        and shot_pixel_hashes[index] == shot_pixel_hashes[index - 1]
    )
    per_scene = {}
    for row, digest in asset_rows:
        scene = row.get("scene") or "unresolved"
        bucket = per_scene.setdefault(scene, {
            "shots_with_asset": 0, "decoded_pixel_shots": 0, "asset_hashes": set(), "decoded_pixel_hashes": set()
        })
        bucket["shots_with_asset"] += 1
        bucket["asset_hashes"].add(digest)
    for row, digest in pixel_rows:
        scene = row.get("scene") or "unresolved"
        bucket = per_scene.setdefault(scene, {
            "shots_with_asset": 0, "asset_hashes": set(), "decoded_pixel_hashes": set()
        })
        bucket["decoded_pixel_shots"] += 1
        bucket["decoded_pixel_hashes"].add(digest)
    return {
        "shots_with_hash_verified_background": len(asset_rows),
        "unique_background_asset_hashes": len(unique_hashes),
        "reused_background_shots": max(0, len(asset_rows) - len(unique_hashes)),
        "adjacent_repeated_backgrounds": adjacent_repeats,
        "background_asset_diversity_ratio": round(len(unique_hashes) / len(asset_rows), 4) if asset_rows else 0.0,
        "shots_with_decoded_pixel_fingerprint": len(pixel_rows),
        "unique_decoded_background_pixel_hashes": len(unique_pixel_hashes),
        "reused_decoded_pixel_shots": max(0, len(pixel_rows) - len(unique_pixel_hashes)),
        "adjacent_repeated_decoded_backgrounds": adjacent_pixel_repeats,
        "per_scene": {scene: {
            "shots_with_asset": values["shots_with_asset"],
            "unique_asset_hashes": len(values["asset_hashes"]),
            "reused_shots": max(0, values["shots_with_asset"] - len(values["asset_hashes"])),
            "shots_with_decoded_pixel_fingerprint": values["decoded_pixel_shots"],
            "unique_decoded_pixel_variants": len(values["decoded_pixel_hashes"]),
            "decoded_pixel_reused_shots": max(
                0, values["decoded_pixel_shots"] - len(values["decoded_pixel_hashes"])
            ),
        } for scene, values in sorted(per_scene.items())},
        "interpretation": (
            "File hashes and exact decoded RGB pixel fingerprints only. Different "
            "decoded fingerprints do not prove different depicted content; these "
            "metrics are diagnostic rather than semantic approval."
        ),
    }


def finish(video_path, *, renderer, expected_shots=None):
    """After encoding succeeds, link the actual MP4 hash to each shot decision."""
    state = _ACTIVE.get()
    _ACTIVE.set(None)
    if state is None:
        return None
    count = state["shot_count"]
    if expected_shots is not None and int(expected_shots) != count:
        raise RuntimeError("asset audit plan length changed")
    shots = [state["shots"].get(i) for i in range(1, count + 1)]
    if not shots or any(row is None for row in shots):
        raise RuntimeError("asset audit incomplete: production compositor did not observe every shot")
    if any(row["status"] in ("manifest_missing", "selected_no_pixel_change") for row in shots):
        raise RuntimeError("asset audit: missing validated pack or ineffective compositing")
    path = Path(video_path)
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError("asset audit requires a successful nonempty encoded MP4")
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    counts = {}
    for row in shots:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    result = {
        "schema_version": 1,
        "content_id": state["content_id"],
        "title": state["title"],
        "renderer": renderer,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "shot_count": count,
        "composited_shots": counts.get("composited", 0),
        "asset_coverage_ratio": round(counts.get("composited", 0) / count, 4) if count else 0.0,
        "asset_coverage_status": "none" if not counts.get("composited", 0) else ("full" if counts.get("composited", 0) == count else "partial"),
        "statuses": counts,
        "visual_diversity": _visual_diversity_summary(shots),
        "video_sha256": h.hexdigest(),
        "video_bytes": path.stat().st_size,
        "evidence_scope": (
            "Per-shot background source hash and pixel difference measured inside "
            "the actual Studio frame compositor, linked to the encoded MP4 hash. "
            "Not proof of foreground asset use, semantic accuracy, or decoded YouTube pixels."
        ),
        "shots": shots,
    }
    if result["asset_coverage_status"] == "none":
        print("ASTRA_ASSET_COVERAGE_WARNING=zero_verified_backgrounds_composited", flush=True)
    directory = Path(os.getenv("ASTRA_ASSET_AUDIT_DIR", "runtime-health/asset-usage"))
    directory.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]", "-", state["content_id"])[:72] or "untitled"
    suffix = hashlib.sha256(state["content_id"].encode("utf-8")).hexdigest()[:12]
    receipt = directory / f"{safe}-{suffix}.json"
    receipt.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    # Review-only decoded MP4 samples. Never treat pixel evidence as semantic
    # approval or let a diagnostic failure alter publication eligibility.
    if os.getenv("ASTRA_VISUAL_REVIEW_SHEET") == "1":
        try:
            from astra_v2.render_contact_sheet import create_contact_sheet
            review_dir = Path(os.getenv(
                "ASTRA_VISUAL_REVIEW_DIR", "runtime-health/visual-review"))
            review_source = state.get("review_source")
            beat_times = (review_source.get("beat_midpoint_times_seconds")
                          if isinstance(review_source, dict) else None)
            reference_candidates = {}
            for beat in (review_source.get("beats", [])
                         if isinstance(review_source, dict) else []):
                reference = beat.get("character_reference_artwork")
                if (isinstance(reference, dict)
                        and reference.get("status") == "verified_reference_artwork"):
                    key = (reference.get("character_bible_id"), reference.get("path"),
                           reference.get("sha256"))
                    reference_candidates[key] = {
                        "character_bible_id": reference.get("character_bible_id"),
                        "path": reference.get("path"),
                        "sha256": reference.get("sha256"),
                    }
            reference_artwork = list(reference_candidates.values()) or None
            wardrobe_candidates = {}
            for beat in (state.get("review_source", {}).get("beats", [])
                         if isinstance(state.get("review_source"), dict) else []):
                reference = beat.get("wardrobe_reference_artwork")
                if (isinstance(reference, dict)
                        and reference.get("status") == "verified_reference_artwork"):
                    key = (reference.get("wardrobe_id"), reference.get("path"),
                           reference.get("sha256"))
                    wardrobe_candidates[key] = {
                        "wardrobe_id": reference.get("wardrobe_id"),
                        "path": reference.get("path"),
                        "sha256": reference.get("sha256"),
                    }
            wardrobe_reference_artwork = list(wardrobe_candidates.values()) or None
            evidence = create_contact_sheet(
                path, review_dir / f"{safe}-{suffix}.jpg",
                sample_times_seconds=beat_times,
                reference_artwork=reference_artwork,
                wardrobe_reference_artwork=wardrobe_reference_artwork)
            if evidence["source_mp4_sha256"] != result["video_sha256"]:
                raise RuntimeError("review_frame_source_hash_mismatch")
            print("ASTRA_VISUAL_REVIEW_SHEET=" + json.dumps(
                evidence, sort_keys=True), flush=True)
            # Bind actual decoded MP4 samples to the exact authored narration,
            # visual prompts and compositor decisions, WITHOUT auto-approving.
            if state.get("review_source") is not None:
                try:
                    from astra_v2.story_visual_review_packet import write_packet
                    packet = write_packet(
                        state["review_source"], result,
                        json.loads(Path(evidence["manifest"]).read_text(encoding="utf-8")),
                        Path(evidence["path"]).with_suffix(".story-review.json"),
                        contact_sheet_path=evidence["path"],
                    )
                    print("ASTRA_STORY_VISUAL_REVIEW_PACKET=" + json.dumps(
                        packet, sort_keys=True), flush=True)
                except (OSError, ValueError, TypeError, KeyError) as error:
                    print("ASTRA_STORY_VISUAL_REVIEW_PACKET=" + json.dumps({
                        "status": "unavailable", "reason_type": type(error).__name__,
                        "semantic_quality": "not_verified", "publication_approval": False,
                    }, sort_keys=True), flush=True)
        except Exception as exc:
            # Log only fixed diagnostic codes: never echo exception text, paths,
            # subprocess stderr, credentials, or other potentially private data.
            known_reasons = {
                "video_decode_unavailable", "missing_video_stream",
                "video_duration_unavailable", "frame_decode_failed",
                "missing_decoded_frame", "review_frame_source_hash_mismatch",
            }
            reason = str(exc) if type(exc) is RuntimeError and str(exc) in known_reasons else "unspecified"
            print("ASTRA_VISUAL_REVIEW_SHEET=" + json.dumps({
                "status": "unavailable", "exception_type": type(exc).__name__,
                "reason": reason, "semantic_quality": "not_verified",
            }, sort_keys=True), flush=True)
    print("ASTRA_ASSET_USAGE_RECEIPT=" + json.dumps({
        "path": str(receipt), "content_id": result["content_id"],
        "shot_count": count, "composited_shots": result["composited_shots"],
        "video_sha256": result["video_sha256"],
    }, sort_keys=True), flush=True)
    return {"path": str(receipt), "shot_count": count,
            "composited_shots": result["composited_shots"],
            "video_sha256": result["video_sha256"], "statuses": counts,
            "asset_coverage_ratio": result["asset_coverage_ratio"],
            "asset_coverage_status": result["asset_coverage_status"]}
