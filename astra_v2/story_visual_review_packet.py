"""Offline, inspection-only storyboard-to-MP4 review packet for ASTRA fiction.

Four decoded frame samples do not prove that any narrated event occurred.
The packet binds a storyboard snapshot, asset compositor receipt and sampled
video to the same encoded MP4 SHA256. It never grants publication approval.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from astra_v2.scene_visual_relevance_review import build_scene_visual_relevance_review

MAX_BEATS = 24
MAX_SHOTS = 48
MAX_FIELD_CHARS = 600
MAX_SCENE_PROPS = 24


def _scene_props(value):
    """Keep only a bounded list of authored prop identifiers for comparison."""
    if not isinstance(value, list):
        return [], "not_declared"
    props = []
    invalid = False
    for item in value[:MAX_SCENE_PROPS]:
        if not isinstance(item, str):
            invalid = True
            continue
        item = item.strip()
        if not item or len(item) > 80 or any(ch.isspace() for ch in item):
            invalid = True
            continue
        if item in props:
            invalid = True
            continue
        props.append(item)
    if len(value) > MAX_SCENE_PROPS:
        invalid = True
    return props, ("invalid_metadata" if invalid else ("declared" if props else "not_declared"))


def _text(value):
    return value.strip()[:MAX_FIELD_CHARS] if isinstance(value, str) else ""


def _midpoint(shot):
    """Return a rounded, actual narration-shot midpoint or no alignment."""
    if not isinstance(shot, dict):
        return None
    raw_start, raw_duration = shot.get("start"), shot.get("duration")
    # Reject booleans and numeric strings: only actual JSON numbers can
    # establish timing evidence for a decoded frame.
    if (type(raw_start) not in (int, float)
            or type(raw_duration) not in (int, float)):
        return None
    start, duration = float(raw_start), float(raw_duration)
    if (not math.isfinite(start) or not math.isfinite(duration)
            or start < 0 or duration <= 0 or start + duration > 3600):
        return None
    return round(start + duration / 2, 3)


def _actor_actions(value):
    """Bound an explicit actor-to-motion map for review; never infer pixels."""
    if not isinstance(value, dict):
        return {}, "not_declared"
    result = {}
    invalid = False
    for actor, action in list(value.items())[:12]:
        if (not isinstance(actor, str) or not isinstance(action, str)
                or not actor.strip() or not action.strip()
                or len(actor.strip()) > 40 or len(action.strip()) > 40):
            invalid = True
            continue
        key, cue = actor.strip().lower(), action.strip().lower()
        if key in result:
            invalid = True
            continue
        result[key] = cue
    if len(value) > 12:
        invalid = True
    return result, ("invalid_metadata" if invalid else
                    ("declared" if result else "not_declared"))


def _actor_action_metadata_status(beat, shot):
    authored, authored_status = _actor_actions(beat.get("story_actor_actions"))
    planned, planned_status = _actor_actions(shot.get("story_actor_actions"))
    if authored_status == "invalid_metadata" or planned_status == "invalid_metadata":
        return "invalid_metadata"
    if authored_status == "not_declared":
        return "not_declared"
    if planned_status == "not_declared":
        return "missing_in_plan"
    return "matched_in_metadata" if authored == planned else "mismatch"


def _human_action_metadata_status(beat, shot):
    """Compare action IDENTIFIERS only; never infer action visible in MP4."""
    authored = _text(beat.get("story_human_action"))
    rendered = _text(shot.get("story_human_action"))
    if not authored:
        return "not_declared"
    if not rendered:
        return "missing_in_plan"
    return "matched_in_metadata" if authored == rendered else "mismatch"


def _character_contract_status(beat, shot):
    """Compare approved identity/wardrobe IDs as metadata, never as visual proof."""
    authored = beat.get("story_human_character")
    planned = shot.get("story_human_character")
    if not isinstance(authored, dict):
        return "not_declared"
    if not isinstance(planned, dict):
        return "missing_in_plan"
    keys = ("character_bible_id", "wardrobe_id")
    if any(not isinstance(authored.get(key), str) or not authored.get(key).strip()
           for key in keys):
        return "invalid_authored_contract"
    if any(not isinstance(planned.get(key), str) or not planned.get(key).strip()
           for key in keys):
        return "invalid_planned_contract"
    return "matched_in_metadata" if all(
        authored[key] == planned[key] for key in keys
    ) else "mismatch"


def _resolve_reference_artwork(reference_id, manifest, *, root=None, identity_field="character_bible_id"):
    """Resolve only an explicitly approved, hash-pinned local reference image."""
    if not reference_id:
        return {"status": "not_applicable"}
    if not isinstance(manifest, dict):
        return {"status": "not_configured"}
    entry = manifest.get(reference_id)
    if not isinstance(entry, dict):
        return {"status": "not_configured"}
    relative = entry.get("path")
    expected = entry.get("sha256")
    if (not isinstance(relative, str) or not relative.strip()
            or Path(relative).is_absolute()
            or not isinstance(expected, str) or len(expected) != 64
            or any(c not in "0123456789abcdef" for c in expected)):
        return {"status": "invalid_reference_manifest"}
    base = Path(root or Path.cwd()).resolve()
    image = (base / relative).resolve()
    try:
        image.relative_to(base)
    except ValueError:
        return {"status": "invalid_reference_manifest"}
    if image.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        return {"status": "invalid_reference_manifest"}
    if not image.is_file() or image.stat().st_size == 0:
        return {"status": "reference_artwork_missing"}
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    if digest != expected:
        return {"status": "reference_artwork_hash_mismatch"}
    return {
        "status": "verified_reference_artwork",
        "path": relative,
        "sha256": digest,
        identity_field: reference_id,
    }


def snapshot(story, plan=None, *, character_reference_manifest=None, wardrobe_reference_manifest=None, reference_root=None):
    """Capture an immutable, bounded visual checklist before video encoding."""
    if not isinstance(story, dict) or story.get("genre") != "fiction":
        return None
    beats = story.get("story_beats")
    if not isinstance(beats, list) or not 2 <= len(beats) <= MAX_BEATS:
        return {"status": "invalid_storyboard", "content_id": _text(story.get("content_id"))}
    from astra_v2.editorial_approval_manifest import story_digest
    try:
        digest = story_digest(story)
    except (TypeError, ValueError, OverflowError):
        return {"status": "invalid_storyboard", "content_id": _text(story.get("content_id"))}

    plan = plan if isinstance(plan, (list, tuple)) and len(plan) <= MAX_SHOTS else []
    expected = []
    for i, beat in enumerate(beats, 1):
        if not isinstance(beat, dict):
            return {"status": "invalid_storyboard", "content_id": _text(story.get("content_id"))}
        shot = plan[i - 1] if i <= len(plan) and isinstance(plan[i - 1], dict) else {}
        expected.append({
            "beat": i,
            "speech": _text(beat.get("speech")),
            "visual_prompt": _text(beat.get("visual_prompt") or beat.get("visual")),
            "visual_prompt_provenance": ("authored_visual_prompt"
                                         if _text(beat.get("visual_prompt"))
                                         else "fallback_visual_label"),
            "story_beat": _text(beat.get("story_beat")),
            "planned_visual": _text(shot.get("visual") or beat.get("visual")),
            "planned_subject": _text(shot.get("story_subject")),
            # Generic Studio action (idle/open/pick) and the explicit human
            # performance cue are different fields. Preserve BOTH for a
            # reviewer; never silently present idle as the narrated action.
            "planned_action": _text(shot.get("story_action")),
            "authored_actor_actions": _actor_actions(
                beat.get("story_actor_actions"))[0],
            "planned_actor_actions": _actor_actions(
                shot.get("story_actor_actions"))[0],
            "actor_action_metadata_status": _actor_action_metadata_status(beat, shot),
            "authored_human_actor": _text(beat.get("story_human_actor")),
            "authored_human_action": _text(beat.get("story_human_action")),
            "planned_human_actor": _text(shot.get("story_human_actor")),
            "planned_human_action": _text(shot.get("story_human_action")),
            "human_action_metadata_status": _human_action_metadata_status(beat, shot),
            "authored_character_bible_id": _text(
                (beat.get("story_human_character") or {}).get("character_bible_id")
                if isinstance(beat.get("story_human_character"), dict) else ""),
            "planned_character_bible_id": _text(
                (shot.get("story_human_character") or {}).get("character_bible_id")
                if isinstance(shot.get("story_human_character"), dict) else ""),
            "authored_wardrobe_id": _text(
                (beat.get("story_human_character") or {}).get("wardrobe_id")
                if isinstance(beat.get("story_human_character"), dict) else ""),
            "planned_wardrobe_id": _text(
                (shot.get("story_human_character") or {}).get("wardrobe_id")
                if isinstance(shot.get("story_human_character"), dict) else ""),
            "character_contract_metadata_status": _character_contract_status(beat, shot),
            "character_reference_artwork": _resolve_reference_artwork(
                _text((beat.get("story_human_character") or {}).get("character_bible_id"))
                if isinstance(beat.get("story_human_character"), dict) else "",
                character_reference_manifest, root=reference_root),
            "wardrobe_reference_artwork": _resolve_reference_artwork(
                _text((beat.get("story_human_character") or {}).get("wardrobe_id"))
                if isinstance(beat.get("story_human_character"), dict) else "",
                wardrobe_reference_manifest, root=reference_root,
                identity_field="wardrobe_id"),
            "authored_environment": _text(beat.get("story_environment")),
            "planned_environment": _text(shot.get("story_environment")),
            "authored_props": _scene_props(beat.get("story_props"))[0],
            "authored_props_status": _scene_props(beat.get("story_props"))[1],
            "planned_props": _scene_props(shot.get("story_props"))[0],
            "planned_props_status": _scene_props(shot.get("story_props"))[1],
            "planned_midpoint_seconds": _midpoint(shot),
        })
    # The four-frame review sheet can be aligned only when the encoded
    # four-beat narration plan supplies actual, strictly increasing timings.
    # Never guess shot times from equal quarters or narrative order.
    midpoints = [beat["planned_midpoint_seconds"] for beat in expected]
    aligned_times = (
        midpoints if len(expected) == len(plan) and len(expected) >= 2
        and all(t is not None for t in midpoints)
        and all(a < b for a, b in zip(midpoints, midpoints[1:]))
        else None
    )
    return {
        "beat_midpoint_times_seconds": aligned_times,
        "status": "captured" if expected else "invalid_storyboard",
        "content_id": _text(story.get("content_id")),
        "title": _text(story.get("title")),
        "story_sha256": digest,
        "beats": expected,
        "planned_shots": len(plan),
    }


def _shot_asset_evidence(shot):
    """Expose bounded, hash-pinned per-shot compositor facts for human review."""
    if not isinstance(shot, dict):
        return {"status": "not_aligned"}
    asset = shot.get("asset")
    if not isinstance(asset, dict):
        asset = None
    asset_hash = asset.get("sha256") if asset else None
    hash_valid = (isinstance(asset_hash, str) and len(asset_hash) == 64
                  and all(char in "0123456789abcdef" for char in asset_hash))
    return {
        "shot": shot.get("shot") if type(shot.get("shot")) is int else None,
        "scene": _text(shot.get("scene")) or None,
        "scene_source": _text(shot.get("scene_source")) or None,
        "matched_term": _text(shot.get("matched_term")) or None,
        "compositor_status": _text(shot.get("status")) or "unknown",
        "pixel_changed": shot.get("pixel_changed") if type(shot.get("pixel_changed")) is bool else None,
        "asset": ({
            "id": _text(asset.get("id")) or None,
            "path": _text(asset.get("path")) or None,
            "sha256": asset_hash if hash_valid else None,
            "hash_verified_format": hash_valid,
            "license": _text(asset.get("license")) or None,
            "source": _text(asset.get("source")) or None,
            "artist": _text(asset.get("artist")) or None,
        } if asset else None),
        "evidence_scope": "Compositor receipt only; not proof of semantic scene match or decoded final-frame appearance.",
    }


def _candidate_clip_evidence(records, shot_count):
    """Validate Agnes source clips as separate candidate evidence, never final-MP4 proof."""
    if records is None:
        return {}
    if not isinstance(records, list) or len(records) > MAX_SHOTS:
        raise ValueError("invalid_agnes_candidate_clip_receipts")
    observed = {}
    for row in records:
        if not isinstance(row, dict) or type(row.get("shot_index")) is not int:
            raise ValueError("invalid_agnes_candidate_clip_receipt_identity")
        shot_index = row["shot_index"]
        receipt = row.get("receipt")
        if not 1 <= shot_index <= shot_count or shot_index in observed:
            raise ValueError("duplicate_or_out_of_range_agnes_candidate_clip")
        if (not isinstance(receipt, dict) or receipt.get("schema_version") != 1
                or receipt.get("provider") != "agnes"
                or receipt.get("visual_review_status") != "pending"
                or receipt.get("publication_approved") is not False):
            raise ValueError("invalid_agnes_candidate_clip_receipt")
        model, task_id = receipt.get("model"), receipt.get("task_id")
        candidate = receipt.get("candidate")
        samples = receipt.get("decoded_frame_samples")
        if (not isinstance(model, str) or not model.strip() or len(model) > 128
                or not isinstance(task_id, str) or not task_id.strip() or len(task_id) > 256
                or not isinstance(candidate, dict) or not isinstance(samples, list)
                or len(samples) != 3):
            raise ValueError("invalid_agnes_candidate_clip_metadata")
        file_hash = candidate.get("file_sha256")
        size = candidate.get("size_bytes")
        duration = candidate.get("duration_seconds")
        width, height = candidate.get("width"), candidate.get("height")
        if (not isinstance(file_hash, str) or len(file_hash) != 64
                or any(c not in "0123456789abcdef" for c in file_hash)
                or type(size) is not int or size <= 0
                or type(duration) not in (int, float) or not math.isfinite(duration)
                or not 1 <= duration <= 15
                or type(width) is not int or type(height) is not int
                or not 256 <= width <= 1920 or not 256 <= height <= 1920):
            raise ValueError("invalid_agnes_candidate_clip_media")
        sample_rows = []
        for index, sample in enumerate(samples):
            if (not isinstance(sample, dict) or sample.get("sample_index") != index
                    or type(sample.get("requested_timestamp_seconds")) not in (int, float)
                    or not math.isfinite(sample["requested_timestamp_seconds"])
                    or not 0 <= sample["requested_timestamp_seconds"] <= duration
                    or sample.get("width") != width or sample.get("height") != height):
                raise ValueError("invalid_agnes_candidate_clip_sample")
            fingerprint = sample.get("decoded_rgb_sha256")
            if (not isinstance(fingerprint, str) or len(fingerprint) != 64
                    or any(c not in "0123456789abcdef" for c in fingerprint)):
                raise ValueError("invalid_agnes_candidate_clip_fingerprint")
            sample_rows.append({
                "sample_index": index,
                "requested_timestamp_seconds": sample["requested_timestamp_seconds"],
                "width": width, "height": height,
                "decoded_rgb_sha256": fingerprint,
            })
        observed[shot_index] = {
            "provider": "agnes", "model": model.strip(), "task_id": task_id.strip(),
            "candidate_file_sha256": file_hash, "candidate_size_bytes": size,
            "candidate_duration_seconds": duration, "width": width, "height": height,
            "container": _text(candidate.get("container")) or None,
            "video_codec": _text(candidate.get("video_codec")) or None,
            "audio_streams": candidate.get("audio_streams")
                if type(candidate.get("audio_streams")) is int else None,
            "decoded_frame_samples": sample_rows,
            "visual_review_status": "pending", "publication_approved": False,
            "association_scope": "planned_shot_index_only; candidate is not part of final MP4 evidence",
        }
    return observed


def build_packet(source, asset_receipt, contact_manifest, *, candidate_clip_receipts=None):
    """Validate evidence identities; the only review decision is unverified."""
    if not isinstance(source, dict) or source.get("status") != "captured":
        raise ValueError("storyboard_snapshot_unavailable")
    source_beats = source.get("beats")
    planned_shots = source.get("planned_shots")
    if (not isinstance(source_beats, list)
            or not 2 <= len(source_beats) <= MAX_BEATS
            or type(planned_shots) is not int
            or not 0 <= planned_shots <= MAX_SHOTS
            or any(not isinstance(beat, dict)
                   or type(beat.get("beat")) is not int
                   or beat.get("beat") != index
                   for index, beat in enumerate(source_beats, 1))):
        raise ValueError("invalid_storyboard_beat_identity")
    if not isinstance(asset_receipt, dict) or not isinstance(contact_manifest, dict):
        raise ValueError("visual_evidence_missing")
    digest = asset_receipt.get("video_sha256")
    if (not isinstance(digest, str) or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)
            or digest != contact_manifest.get("source_mp4_sha256")):
        raise ValueError("encoded_video_hash_mismatch")
    sheet_digest = contact_manifest.get("contact_sheet_sha256")
    if (not isinstance(sheet_digest, str) or len(sheet_digest) != 64
            or any(c not in "0123456789abcdef" for c in sheet_digest)):
        raise ValueError("contact_sheet_hash_missing")
    if source["content_id"] != asset_receipt.get("content_id"):
        raise ValueError("story_asset_identity_mismatch")
    shot_count = asset_receipt.get("shot_count")
    shots = asset_receipt.get("shots")
    if (type(shot_count) is not int or not 1 <= shot_count <= MAX_SHOTS
            or not isinstance(shots, list) or len(shots) != shot_count):
        raise ValueError("invalid_asset_shot_receipt")
    count = contact_manifest.get("sample_count")
    times = contact_manifest.get("sample_times_seconds")
    if (type(count) is not int or not 1 <= count <= MAX_BEATS
            or not isinstance(times, list) or len(times) != count
            or any(type(t) not in (float, int) or not math.isfinite(t)
                   or t < 0 or t > 3600 for t in times)
            or any(left >= right for left, right in zip(times, times[1:]))):
        raise ValueError("invalid_decoded_frame_samples")

    def reference_set(field, id_key):
        expected = {}
        for beat in source["beats"]:
            reference = beat.get(field)
            if isinstance(reference, dict) and reference.get("status") == "verified_reference_artwork":
                expected[(reference.get(id_key), reference.get("sha256"))] = reference
        return expected

    def observed_reference_set(value, id_key, label):
        if value is None or value == {"status": "not_configured"}:
            return {}
        values = value if isinstance(value, list) else [value]
        observed = {}
        observed_ids = set()
        for item in values:
            reference_id = item.get(id_key) if isinstance(item, dict) else None
            reference_hash = item.get("sha256") if isinstance(item, dict) else None
            if (not isinstance(item, dict)
                    or item.get("status") != "verified_reference_artwork"
                    or not isinstance(reference_id, str) or not reference_id.strip()
                    or not isinstance(reference_hash, str)
                    or len(reference_hash) != 64
                    or any(char not in "0123456789abcdef" for char in reference_hash)):
                raise ValueError(f"invalid_contact_sheet_{label}_reference_artwork")
            if reference_id in observed_ids:
                raise ValueError(f"duplicate_contact_sheet_{label}_reference_artwork")
            observed_ids.add(reference_id)
            key = (reference_id, reference_hash)
            observed[key] = item
        return observed

    expected_references = reference_set("character_reference_artwork", "character_bible_id")
    observed_references = observed_reference_set(
        contact_manifest.get("reference_artwork"), "character_bible_id", "character")
    if set(expected_references) != set(observed_references):
        raise ValueError("contact_sheet_reference_artwork_mismatch")
    expected_wardrobes = reference_set("wardrobe_reference_artwork", "wardrobe_id")
    observed_wardrobes = observed_reference_set(
        contact_manifest.get("wardrobe_reference_artwork"), "wardrobe_id", "wardrobe")
    if set(expected_wardrobes) != set(observed_wardrobes):
        raise ValueError("contact_sheet_wardrobe_reference_mismatch")
    # Only explicitly sampled narration midpoints may claim timestamp
    # alignment. This is NOT proof that the pixels depict the authored action.
    planned_times = source.get("beat_midpoint_times_seconds")
    strategy = contact_manifest.get("sample_strategy")
    aligned = (
        strategy == "planned_beat_midpoints"
        and isinstance(planned_times, list)
        and len(planned_times) == count
        and shot_count == len(source["beats"]) == count
        and all(type(t) in (int, float) and math.isfinite(t)
                and 0 <= t <= 3600 for t in planned_times)
        and all(a < b for a, b in zip(planned_times, planned_times[1:]))
        and all(abs(a - b) <= 0.001 for a, b in zip(times, planned_times))
    )
    if strategy == "planned_beat_midpoints" and not aligned:
        raise ValueError("storybeat_frame_timestamps_mismatch")
    # Bind receipt entries by their explicit shot number, never by list order.
    # Missing, duplicate, or malformed shot numbers make scene evidence unaligned.
    shot_map = {}
    shot_map_valid = True
    for item in shots:
        number = item.get("shot") if isinstance(item, dict) else None
        if type(number) is not int or not 1 <= number <= shot_count or number in shot_map:
            shot_map_valid = False
            continue
        shot_map[number] = item
    shot_map_valid = (
        shot_map_valid
        and len(shot_map) == shot_count
        and shot_count == len(source["beats"])
    )
    aligned = aligned and shot_map_valid
    # Uniform samples are NOT guaranteed to align with story shots, even
    # when their count happens to match the storyboard beat count.
    candidate_evidence = _candidate_clip_evidence(candidate_clip_receipts, shot_count)
    rows = []
    review_blockers = []
    for beat in source["beats"]:
        i = beat["beat"]
        shot = shot_map.get(i) if shot_map_valid else None
        character_status = beat.get("character_contract_metadata_status")
        action_status = beat.get("human_action_metadata_status")
        has_character = bool(beat.get("authored_character_bible_id"))
        has_human_action = bool(beat.get("authored_human_action"))
        identity_attention = (
            "high" if character_status in (
                "mismatch", "missing_in_plan", "invalid_authored_contract",
                "invalid_planned_contract"
            ) else ("required" if has_character else "not_applicable")
        )
        action_attention = (
            "required" if has_human_action else "not_applicable"
        )
        wardrobe_reference = beat.get("wardrobe_reference_artwork") or {}
        wardrobe_reference_status = (wardrobe_reference.get("status", "not_configured")
                                      if isinstance(wardrobe_reference, dict)
                                      else "invalid_reference_manifest")
        wardrobe_reference_verified = wardrobe_reference_status == "verified_reference_artwork"
        wardrobe_reference_review = {
            "review_required": bool(beat.get("authored_wardrobe_id")),
            "status": ("reference_available_pending_human_comparison"
                       if wardrobe_reference_verified else
                       ("not_applicable" if not beat.get("authored_wardrobe_id")
                        else "missing_or_unverified")),
            "blocking": bool(beat.get("authored_wardrobe_id")
                             and not wardrobe_reference_verified),
            "source_status": wardrobe_reference_status,
        }
        if beat.get("authored_wardrobe_id") and not wardrobe_reference_verified:
            review_blockers.append({
                "code": "wardrobe_reference_artwork_missing_or_unverified",
                "beat": i,
                "wardrobe_id": beat.get("authored_wardrobe_id"),
                "reference_status": wardrobe_reference_status,
                "message": "Provide approved, hash-verified wardrobe reference artwork before completing clothing-continuity review.",
            })
        reference = beat.get("character_reference_artwork") or {}
        reference_status = reference.get("status", "not_configured") if isinstance(reference, dict) else "invalid_reference_manifest"
        reference_verified = reference_status == "verified_reference_artwork"
        reference_review = {
            "review_required": has_character,
            "status": ("reference_available_pending_human_comparison"
                       if reference_verified else
                       ("not_applicable" if not has_character else "missing_or_unverified")),
            "blocking": bool(has_character and not reference_verified),
            "source_status": reference_status,
        }
        if has_character and not reference_verified:
            review_blockers.append({
                "code": "character_reference_artwork_missing_or_unverified",
                "beat": i,
                "character_bible_id": beat.get("authored_character_bible_id") or None,
                "reference_status": reference_status,
                "message": "Provide approved, hash-verified character reference artwork before completing character identity review.",
            })
        rows.append({
            **beat,
            "agnes_candidate_clip": candidate_evidence.get(i),
            "asset_shot_status": (
                _text(shot.get("status")) if isinstance(shot, dict) else "not_aligned"
            ),
            "scene_asset_evidence": _shot_asset_evidence(shot),
            "visual_relevance_review": build_scene_visual_relevance_review(beat, shot),
            "contact_sheet_frame_index": i if aligned else None,
            # Scene-specific pointer; only attach a decoded frame when its
            # timestamp is proven to match this beat's shot midpoint.
            "scene_visual_evidence": {
                "story_beat_index": i,
                "shot_index": i if isinstance(shot, dict) else None,
                "story_beat_id": beat.get("story_beat") or None,
                "decoded_frame": ({
                    "contact_sheet_frame_index": i,
                    "timestamp_seconds": times[i - 1],
                    "alignment": "timestamp_verified",
                } if aligned else {
                    "contact_sheet_frame_index": None,
                    "timestamp_seconds": None,
                    "alignment": "not_established",
                }),
                "character_reference": {
                    "expected_id": beat.get("authored_character_bible_id") or None,
                    "reference_status": reference_status,
                    "sha256": reference.get("sha256") if reference_verified else None,
                },
                "wardrobe_reference": {
                    "expected_id": beat.get("authored_wardrobe_id") or None,
                    "reference_status": wardrobe_reference_status,
                    "sha256": wardrobe_reference.get("sha256") if wardrobe_reference_verified else None,
                },
                "environment": {
                    "authored": beat.get("authored_environment") or None,
                    "planned": beat.get("planned_environment") or None,
                    "status": ("metadata_match" if beat.get("authored_environment")
                               and beat.get("authored_environment") == beat.get("planned_environment")
                               else ("not_declared" if not beat.get("authored_environment")
                                     else "missing_or_mismatched")),
                    "visual_match": "not_verified",
                },
                "props": {
                    "authored": beat.get("authored_props", []),
                    "planned": beat.get("planned_props", []),
                    "status": ("invalid_metadata" if "invalid_metadata" in (
                                   beat.get("authored_props_status"),
                                   beat.get("planned_props_status"))
                               else ("metadata_match" if beat.get("authored_props")
                                     and beat.get("authored_props") == beat.get("planned_props")
                                     else ("not_declared" if beat.get("authored_props_status") == "not_declared"
                                           else "missing_or_mismatched"))),
                    "visual_match": "not_verified",
                },
                "environment_description": beat.get("planned_environment") or None,
                "asset_compositor_evidence": _shot_asset_evidence(shot),
                "human_visual_verdict": "pending",
            },
            "character_visible": "not_verified",
            "narrated_action_visible": "not_verified",
            "visual_prompt_matches_video": "not_verified",
            "setting_and_prop_continuity": "not_verified",
            # These are explicit human-review tasks, not computer-vision claims.
            # A frame index exists only when the decoder sample is timestamp-aligned.
            "visual_inspection": {
                "character_identity": {
                    "review_required": has_character,
                    "priority": identity_attention,
                    "status": "pending",
                    "compare_against": beat.get("authored_character_bible_id") or None,
                },
                "wardrobe_consistency": {
                    "review_required": bool(beat.get("authored_wardrobe_id")),
                    "priority": identity_attention,
                    "status": "pending",
                    "compare_against": beat.get("authored_wardrobe_id") or None,
                },
                "narrated_human_action": {
                    "review_required": has_human_action,
                    "priority": action_attention,
                    "status": "pending",
                    "compare_against": beat.get("authored_human_action") or None,
                },
                "character_reference_artwork": reference_review,
                "wardrobe_reference_artwork": wardrobe_reference_review,
                "review_frame": i if aligned else None,
                "frame_alignment": "timestamp_verified" if aligned else "not_established",
            },
        })
    return {
        "schema_version": 1,
        "kind": "independent_story_vs_video_inspection_packet",
        "content_id": source["content_id"],
        "title": source["title"],
        "story_sha256": source["story_sha256"],
        "source_mp4_sha256": digest,
        "contact_sheet_sha256": sheet_digest,
        "reference_artwork": list(observed_references.values()) or {"status": "not_configured"},
        "story_beat_count": len(rows),
        "rendered_shot_count": shot_count,
        "frame_sample_count": count,
        "agnes_candidate_clip_evidence": [
            {"shot_index": index, **candidate_evidence[index]}
            for index in sorted(candidate_evidence)
        ],
        "agnes_candidate_clip_count": len(candidate_evidence),
        "sample_times_seconds": times,
        "sample_alignment": "planned_storybeat_midpoints" if aligned else "not_established",
        "review_status": "pending_independent_visual_inspection",
        "review_blockers": review_blockers,
        "review_blocker_count": len(review_blockers),
        "visual_inspection_protocol": {
            "mode": "human_review_required",
            "character_identity": "Compare decoded frame with the approved character bible; metadata IDs alone are not visual proof.",
            "wardrobe_reference_rule": "Compare visible clothing only with the approved, hash-verified wardrobe reference; missing reference blocks completion of clothing-continuity review.",
            "wardrobe_consistency": "Compare visible clothing with the exact approved wardrobe; do not infer unseen details.",
            "narrated_human_action": "Judge only what is visible in the timestamped frame; one frame cannot prove a full action sequence.",
            "unmatched_frame_rule": "Do not assign an unaligned sample to a story beat.",
            "automated_visual_verdict": False,
        },
        "semantic_quality": "not_verified",
        "publication_approval": False,
        "publication_triggered": False,
        "scope": (
            "Human-readable comparison of authored beats, Studio shot metadata, "
            "background compositor evidence, and four decoded MP4 samples. "
            "No automatic confirmation of characters, motion, or story fidelity."
        ),
        "beats": rows,
    }


def write_packet(source, asset_receipt, contact_manifest, output_path, *, contact_sheet_path,
                 candidate_clip_receipts=None):
    """Only write a packet when the actual contact JPEG matches its SHA256."""
    packet = build_packet(source, asset_receipt, contact_manifest,\n                          candidate_clip_receipts=candidate_clip_receipts)
    image = Path(contact_sheet_path)
    if not image.is_file() or image.stat().st_size == 0:
        raise ValueError("contact_sheet_missing")
    digest = hashlib.sha256()
    with image.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != packet["contact_sheet_sha256"]:
        raise ValueError("contact_sheet_hash_mismatch")
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Use the same directory as the already persisted contact sheet.
    dest.write_text(json.dumps(packet, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    return {
        "path": str(dest),
        "content_id": packet["content_id"],
        "story_sha256": packet["story_sha256"],
        "source_mp4_sha256": packet["source_mp4_sha256"],
        "contact_sheet_sha256": packet["contact_sheet_sha256"],
        "story_beat_count": packet["story_beat_count"],
        "review_status": packet["review_status"],
        "review_blocker_count": packet["review_blocker_count"],
        "publication_approval": False,
    }
