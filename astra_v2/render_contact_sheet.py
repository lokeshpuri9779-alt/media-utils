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


def create_contact_sheet(video_path, output_path, *, duration_seconds=None, frame_count=None,
                         sample_times_seconds=None, reference_artwork=None,
                         wardrobe_reference_artwork=None, reference_root=None):
    """Sample actual decoded frames; align all authored beats when timings exist."""
    video = Path(video_path)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    if not video.is_file() or video.stat().st_size == 0:
        raise ValueError("missing_nonempty_video")
    if frame_count is None:
        frame_count = len(sample_times_seconds) if sample_times_seconds is not None else 4
    if type(frame_count) is not int or not 1 <= frame_count <= 24:
        raise ValueError("review_sheet_requires_one_to_24_samples")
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
            strategy = "uniform_quartiles" if frame_count == 4 else "uniform_samples"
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
        def load_reference_entries(value, id_key, label):
            if value is None:
                return [], []
            entries = value if isinstance(value, list) else [value]
            if not 1 <= len(entries) <= 4:
                raise ValueError(f"invalid_{label}_reference_count")
            images, metadata = [], []
            seen = set()
            for entry in entries:
                if not isinstance(entry, dict):
                    raise ValueError(f"invalid_{label}_reference_artwork")
                relative, expected, identity = entry.get("path"), entry.get("sha256"), entry.get(id_key)
                if (not isinstance(relative, str) or not relative
                        or Path(relative).is_absolute() or "\\" in relative
                        or not isinstance(expected, str) or len(expected) != 64
                        or any(ch not in "0123456789abcdef" for ch in expected)
                        or not isinstance(identity, str) or not identity):
                    raise ValueError(f"invalid_{label}_reference_artwork")
                key = (identity, expected)
                if key in seen:
                    raise ValueError(f"duplicate_{label}_reference_artwork")
                seen.add(key)
                base = Path(reference_root or Path.cwd()).resolve()
                ref_path = (base / relative).resolve()
                try:
                    ref_path.relative_to(base)
                except ValueError as exc:
                    raise ValueError(f"invalid_{label}_reference_artwork") from exc
                if ref_path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                    raise ValueError(f"invalid_{label}_reference_artwork")
                if not ref_path.is_file() or ref_path.stat().st_size == 0:
                    raise ValueError(f"{label}_reference_artwork_missing")
                actual = hashlib.sha256(ref_path.read_bytes()).hexdigest()
                if actual != expected:
                    raise ValueError(f"{label}_reference_artwork_hash_mismatch")
                try:
                    image = Image.open(ref_path).convert("RGB")
                except Exception as exc:
                    raise ValueError(f"{label}_reference_artwork_decode_failed") from exc
                images.append(image)
                metadata.append({"status": "verified_reference_artwork", id_key: identity, "sha256": actual})
            return images, metadata

        character_images, character_metadata = load_reference_entries(
            reference_artwork, "character_bible_id", "character")
        wardrobe_images, wardrobe_metadata = load_reference_entries(
            wardrobe_reference_artwork, "wardrobe_id", "wardrobe")
        panel_items_count = len(character_images) + len(wardrobe_images)
        decoded_frames = []
        decoded_samples = []
        sample_rows = max(2, (frame_count + 1) // 2)
        panel_height = max(1280, sample_rows * 640, panel_items_count * 320)
        sheet = Image.new("RGB", (1080 if panel_items_count else 720, panel_height),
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
                decoded_samples.append({
                    "index": i + 1,
                    "requested_time_seconds": timestamp,
                    "decoded_time_seconds": (
                        round(float(selected.pts * video_stream.time_base), 6)
                        if selected.pts is not None else None
                    ),
                    "width": shot.width,
                    "height": shot.height,
                    "decoded_rgb_sha256": hashlib.sha256(
                        str(shot.size).encode("ascii") + b"\\0" + shot.tobytes()
                    ).hexdigest(),
                })
                # Persist the full-resolution decoded sample beside the contact
                # sheet so reviewers can inspect each beat independently.
                frame_name = f"{output.stem}-frame-{i + 1:02d}.png"
                frame_path = output.parent / frame_name
                shot.save(frame_path, format="PNG", optimize=True)
                frame_digest = hashlib.sha256(frame_path.read_bytes()).hexdigest()
                decoded_frames.append({
                    "frame_index": i + 1, "timestamp_seconds": timestamp,
                    "filename": frame_name, "sha256": frame_digest,
                    "width": shot.width, "height": shot.height,
                })
                shot.thumbnail((360, 640), Image.Resampling.LANCZOS)
                tile = Image.new("RGB", (360, 640), (0, 0, 0))
                tile.paste(shot, ((360 - shot.width) // 2, (640 - shot.height) // 2))
                sheet.paste(tile, ((i % 2) * 360, (i // 2) * 640))
            except Exception as exc:
                if isinstance(exc, RuntimeError) and str(exc) == "missing_decoded_frame":
                    raise
                raise RuntimeError("frame_decode_failed") from exc
    panel_items = (
        [("Character: " + item["character_bible_id"], img)
         for item, img in zip(character_metadata, character_images)]
        + [("Wardrobe: " + item["wardrobe_id"], img)
           for item, img in zip(wardrobe_metadata, wardrobe_images)]
    )
    for index, (label, ref_image) in enumerate(panel_items):
        ref_image.thumbnail((360, 296), Image.Resampling.LANCZOS)
        tile = Image.new("RGB", (360, 320), (0, 0, 0))
        tile.paste(ref_image, ((360 - ref_image.width) // 2,
                               24 + (296 - ref_image.height) // 2))
        y = index * 320
        sheet.paste(tile, (720, y))
        panel_draw = ImageDraw.Draw(sheet)
        panel_draw.rectangle((720, y, 1079, y + 23), fill=(0, 0, 0))
        panel_draw.text((728, y + 5), label[:54], fill=(255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    for i, timestamp in enumerate(times):
        x, y = (i % 2) * 360, (i // 2) * 640
        draw.rectangle((x, y, x + 190, y + 24), fill=(0, 0, 0))
        draw.text((x + 8, y + 5), f"Scene {i + 1:02d}  {timestamp:.1f}s", fill=(255, 255, 255))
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
        "decoded_frames": decoded_frames,
        "samples": decoded_samples,
        "reference_artwork": (character_metadata[0] if len(character_metadata) == 1 else character_metadata) or {"status": "not_configured"},
        "wardrobe_reference_artwork": (wardrobe_metadata[0] if len(wardrobe_metadata) == 1 else wardrobe_metadata) or {"status": "not_configured"},
        "visual_review": "required",
        "semantic_quality": "not_verified",
        "publication_approval": False,
        "evidence_scope": (
            f"{frame_count} sampled decoded frames, not a complete video or semantic pass"
        ),
    }
    output.with_suffix(".json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    # Preserve the original singleton-dict API while exposing lists when
    # multiple approved references are present.
    character_result = (character_metadata[0] if len(character_metadata) == 1 else character_metadata) or {"status": "not_configured"}
    wardrobe_result = (wardrobe_metadata[0] if len(wardrobe_metadata) == 1 else wardrobe_metadata) or {"status": "not_configured"}
    return {"path": str(output), "manifest": str(output.with_suffix(".json")),
            "source_mp4_sha256": digest.hexdigest(), "contact_sheet_sha256": sheet_sha256,
            "sample_count": frame_count, "sample_strategy": strategy,
            "reference_artwork": character_result,
            "wardrobe_reference_artwork": wardrobe_result,
            "semantic_quality": "not_verified"}
