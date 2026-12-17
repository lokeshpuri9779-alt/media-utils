"""Bounded, review-only sampled frames from a locally rendered MP4.

The contact sheet is evidence for human inspection, not a semantic pass or
publication approval. It never accesses YouTube or a paid image API.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import av

from PIL import Image, ImageDraw


def create_contact_sheet(video_path, output_path, *, duration_seconds=None, frame_count=4,
                         sample_times_seconds=None, reference_artwork=None,
                         wardrobe_reference_artwork=None, reference_root=None):
    """Sample a few actual decoded frames; fail rather than invent evidence."""
    video = Path(video_path)
    output = Path(output_path)
    if not video.is_file() or video.stat().st_size == 0:
        raise ValueError("missing_nonempty_video")
    if frame_count != 4:
        raise ValueError("review_sheet_requires_four_samples")
    try:
        container = av.open(str(video), mode="r")
    except Exception as exc:
        raise RuntimeError("video_decode_unavailable") from exc
    with container:
        video_stream = next(iter(container.streams.video), None)
        if video_stream is None:
            raise ValueError("missing_video_stream")
        if duration_seconds is None:
            if video_stream.duration is not None and video_stream.time_base is not None:
                duration_seconds = float(video_stream.duration * video_stream.time_base)
            elif container.duration is not None:
                duration_seconds = float(container.duration / av.time_base)
            else:
                raise ValueError("video_duration_unavailable")
        duration = float(duration_seconds)
        if not math.isfinite(duration) or not 0 < duration <= 3600:
            raise ValueError("invalid_video_duration")
        if sample_times_seconds is None:
            times = [round(duration * (2 * i + 1) / (2 * frame_count), 3)
                     for i in range(frame_count)]
            strategy = "uniform_quartiles"
        else:
            if (not isinstance(sample_times_seconds, (list, tuple))
                    or len(sample_times_seconds) != frame_count
                    or any(type(t) not in (int, float) or not math.isfinite(t)
                           or t < 0 or t >= duration for t in sample_times_seconds)):
                raise ValueError("invalid_storybeat_sample_times")
            times = [round(t, 3) for t in sample_times_seconds]
            if any(a >= b for a, b in zip(times, times[1:])):
                raise ValueError("overlapping_storybeat_sample_times")
            strategy = "planned_beat_midpoints"
        reference_image = None
        reference_metadata = {"status": "not_configured"}
        wardrobe_image = None
        wardrobe_metadata = {"status": "not_configured"}
        if reference_artwork is not None:
            if not isinstance(reference_artwork, dict):
                raise ValueError("invalid_reference_artwork")
            relative = reference_artwork.get("path")
            expected = reference_artwork.get("sha256")
            bible_id = reference_artwork.get("character_bible_id")
            if (not isinstance(relative, str) or not relative
                    or Path(relative).is_absolute()
                    or not isinstance(expected, str) or len(expected) != 64
                    or any(c not in "0123456789abcdef" for c in expected)
                    or not isinstance(bible_id, str) or not bible_id):
                raise ValueError("invalid_reference_artwork")
            base = Path(reference_root or Path.cwd()).resolve()
            ref_path = (base / relative).resolve()
            try:
                ref_path.relative_to(base)
            except ValueError as exc:
                raise ValueError("invalid_reference_artwork") from exc
            if ref_path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                raise ValueError("invalid_reference_artwork")
            if not ref_path.is_file() or ref_path.stat().st_size == 0:
                raise ValueError("reference_artwork_missing")
            reference_hash = hashlib.sha256(ref_path.read_bytes()).hexdigest()
            if reference_hash != expected:
                raise ValueError("reference_artwork_hash_mismatch")
            try:
                reference_image = Image.open(ref_path).convert("RGB")
            except Exception as exc:
                raise ValueError("reference_artwork_decode_failed") from exc
            reference_metadata = {
                "status": "verified_reference_artwork",
                "character_bible_id": bible_id,
                "sha256": reference_hash,
            }
        if wardrobe_reference_artwork is not None:
            if not isinstance(wardrobe_reference_artwork, dict):
                raise ValueError("invalid_wardrobe_reference_artwork")
            relative = wardrobe_reference_artwork.get("path")
            expected = wardrobe_reference_artwork.get("sha256")
            wardrobe_id = wardrobe_reference_artwork.get("wardrobe_id")
            if (not isinstance(relative, str) or not relative
                    or Path(relative).is_absolute()
                    or not isinstance(expected, str) or len(expected) != 64
                    or any(c not in "0123456789abcdef" for c in expected)
                    or not isinstance(wardrobe_id, str) or not wardrobe_id):
                raise ValueError("invalid_wardrobe_reference_artwork")
            base = Path(reference_root or Path.cwd()).resolve()
            ref_path = (base / relative).resolve()
            try:
                ref_path.relative_to(base)
            except ValueError as exc:
                raise ValueError("invalid_wardrobe_reference_artwork") from exc
            if ref_path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                raise ValueError("invalid_wardrobe_reference_artwork")
            if not ref_path.is_file() or ref_path.stat().st_size == 0:
                raise ValueError("wardrobe_reference_artwork_missing")
            wardrobe_hash = hashlib.sha256(ref_path.read_bytes()).hexdigest()
            if wardrobe_hash != expected:
                raise ValueError("wardrobe_reference_artwork_hash_mismatch")
            try:
                wardrobe_image = Image.open(ref_path).convert("RGB")
            except Exception as exc:
                raise ValueError("wardrobe_reference_artwork_decode_failed") from exc
            wardrobe_metadata = {
                "status": "verified_reference_artwork",
                "wardrobe_id": wardrobe_id,
                "sha256": wardrobe_hash,
            }
        sheet = Image.new("RGB", (1080 if reference_image is not None else 720, 1280),
                          (24, 24, 24))
        for i, timestamp in enumerate(times):
            try:
                offset = int(timestamp / float(video_stream.time_base))
                container.seek(offset, stream=video_stream, backward=True, any_frame=False)
                selected = None
                for frame in container.decode(video_stream):
                    if frame.pts is not None:
                        frame_time = float(frame.pts * video_stream.time_base)
                        if frame_time >= timestamp:
                            selected = frame
                            break
                    selected = frame
                if selected is None:
                    raise RuntimeError("missing_decoded_frame")
                shot = selected.to_image().convert("RGB")
                shot.thumbnail((360, 640), Image.Resampling.LANCZOS)
                tile = Image.new("RGB", (360, 640), (0, 0, 0))
                tile.paste(shot, ((360 - shot.width) // 2, (640 - shot.height) // 2))
                sheet.paste(tile, ((i % 2) * 360, (i // 2) * 640))
            except Exception as exc:
                if isinstance(exc, RuntimeError) and str(exc) == "missing_decoded_frame":
                    raise
                raise RuntimeError("frame_decode_failed") from exc
    if reference_image is not None:
        reference_image.thumbnail((360, 640), Image.Resampling.LANCZOS)
        reference_tile = Image.new("RGB", (360, 640), (0, 0, 0))
        reference_tile.paste(reference_image, (
            (360 - reference_image.width) // 2,
            (640 - reference_image.height) // 2))
        sheet.paste(reference_tile, (720, 0))
    if wardrobe_image is not None:
        wardrobe_image.thumbnail((360, 640), Image.Resampling.LANCZOS)
        wardrobe_tile = Image.new("RGB", (360, 640), (0, 0, 0))
        wardrobe_tile.paste(wardrobe_image, (
            (360 - wardrobe_image.width) // 2,
            (640 - wardrobe_image.height) // 2))
        sheet.paste(wardrobe_tile, (720, 640))
    draw = ImageDraw.Draw(sheet)
    for i, timestamp in enumerate(times):
        x, y = (i % 2) * 360, (i // 2) * 640
        draw.rectangle((x, y, x + 135, y + 24), fill=(0, 0, 0))
        draw.text((x + 8, y + 5), f"Sample {i + 1}  {timestamp:.1f}s", fill=(255, 255, 255))
    if reference_image is not None:
        draw.rectangle((720, 0, 1079, 24), fill=(0, 0, 0))
        draw.text((728, 5), "Approved character reference", fill=(255, 255, 255))
    if wardrobe_image is not None:
        draw.rectangle((720, 640, 1079, 664), fill=(0, 0, 0))
        draw.text((728, 645), "Approved wardrobe reference", fill=(255, 255, 255))
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, format="JPEG", quality=78, optimize=True)
    # Bind the exact sampled JPEG as well as its source MP4. A replacement
    # contact sheet with unchanged JSON must not pass independent inspection.
    sheet_sha256 = hashlib.sha256(output.read_bytes()).hexdigest()
    digest = hashlib.sha256()
    with video.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    manifest = {
        "schema_version": 1,
        "source_mp4_sha256": digest.hexdigest(),
        "contact_sheet_sha256": sheet_sha256,
        "sample_times_seconds": times,
        "sample_strategy": strategy,
        "sample_count": frame_count,
        "reference_artwork": reference_metadata,
        "wardrobe_reference_artwork": wardrobe_metadata,
        "visual_review": "required",
        "semantic_quality": "not_verified",
        "publication_approval": False,
        "evidence_scope": "Four sampled decoded frames, not a complete video or semantic pass",
    }
    output.with_suffix(".json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return {"path": str(output), "manifest": str(output.with_suffix(".json")),
            "source_mp4_sha256": digest.hexdigest(), "contact_sheet_sha256": sheet_sha256,
            "sample_count": frame_count, "sample_strategy": strategy,
            "reference_artwork": reference_metadata,
            "wardrobe_reference_artwork": wardrobe_metadata,
            "semantic_quality": "not_verified"}
