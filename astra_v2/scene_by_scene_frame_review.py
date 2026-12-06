"""Per-scene decoded-frame contact sheets for human storyboard review.

Samples one actual decoded MP4 frame at each supplied narration-shot midpoint.
This is temporal coverage evidence only; it cannot determine what the pixels
mean or grant editorial/publication approval.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import av
from PIL import Image, ImageDraw
from astra_v2.scene_visual_repetition import visual_repetition_report

MAX_SCENES = 24
TILE_WIDTH = 320
TILE_HEIGHT = 568
COLUMNS = 3


def validate_midpoints(values, duration):
    if not isinstance(values, (list, tuple)) or not 1 <= len(values) <= MAX_SCENES:
        raise ValueError("scene_midpoints_must_contain_1_to_24_values")
    if not math.isfinite(float(duration)) or not 0 < float(duration) <= 3600:
        raise ValueError("invalid_video_duration")
    times = []
    for value in values:
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("invalid_scene_midpoint")
        if value < 0 or value >= duration:
            raise ValueError("scene_midpoint_outside_video")
        times.append(round(float(value), 3))
    if any(left >= right for left, right in zip(times, times[1:])):
        raise ValueError("scene_midpoints_must_be_strictly_increasing")
    return times


def create_scene_review_sheet(video_path, output_path, scene_midpoints_seconds):
    video = Path(video_path)
    output = Path(output_path)
    if not video.is_file() or video.stat().st_size == 0:
        raise ValueError("missing_nonempty_video")

    try:
        container = av.open(str(video), mode="r")
    except Exception as exc:
        raise RuntimeError("video_decode_unavailable") from exc

    with container:
        stream = next(iter(container.streams.video), None)
        if stream is None:
            raise ValueError("missing_video_stream")
        if stream.duration is not None and stream.time_base is not None:
            duration = float(stream.duration * stream.time_base)
        elif container.duration is not None:
            duration = float(container.duration / av.time_base)
        else:
            raise ValueError("video_duration_unavailable")
        times = validate_midpoints(scene_midpoints_seconds, duration)

        samples = []
        next_index = 0
        try:
            for frame in container.decode(stream):
                if frame.pts is None:
                    continue
                frame_time = float(frame.pts * stream.time_base)
                if next_index < len(times) and frame_time >= times[next_index]:
                    samples.append((next_index + 1, times[next_index], frame.to_image().convert("RGB")))
                    next_index += 1
                if next_index == len(times):
                    break
        except Exception as exc:
            raise RuntimeError("video_frame_decode_failed") from exc
        if len(samples) != len(times):
            raise ValueError("not_all_scene_midpoints_decoded")

    repetition = visual_repetition_report([row[2] for row in samples])
    rows = (len(samples) + COLUMNS - 1) // COLUMNS
    sheet = Image.new("RGB", (COLUMNS * TILE_WIDTH, rows * TILE_HEIGHT), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    entries = []
    for index, timestamp, image in samples:
        image.thumbnail((TILE_WIDTH, TILE_HEIGHT - 28), Image.Resampling.LANCZOS)
        x = ((index - 1) % COLUMNS) * TILE_WIDTH
        y = ((index - 1) // COLUMNS) * TILE_HEIGHT
        sheet.paste(image, (x + (TILE_WIDTH - image.width) // 2,
                            y + 28 + (TILE_HEIGHT - 28 - image.height) // 2))
        draw.rectangle((x, y, x + TILE_WIDTH, y + 25), fill=(0, 0, 0))
        draw.text((x + 8, y + 6), f"Scene {index:02d} | {timestamp:.3f}s",
                  fill=(255, 255, 255))
        entries.append({"scene_id": f"{index:03d}", "sample_time_seconds": timestamp,
                        "frame_decoded": True})

    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, format="JPEG", quality=82, optimize=True)
    sheet_hash = hashlib.sha256(output.read_bytes()).hexdigest()
    digest = hashlib.sha256()
    with video.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    manifest = {
        "schema_version": 1,
        "source_mp4_sha256": digest.hexdigest(),
        "contact_sheet_sha256": sheet_hash,
        "scene_count": len(entries),
        "scenes": entries,
        "coverage": "one decoded frame at each supplied scene midpoint",
        "visual_repetition": repetition,
        "pixel_semantics": "not_verified",
        "human_visual_review_required": True,
        "approved_for_publication": False,
    }
    output.with_suffix(".json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return {"path": str(output), "manifest": str(output.with_suffix(".json")),
            "scene_count": len(entries), "source_mp4_sha256": digest.hexdigest(),
            "contact_sheet_sha256": sheet_hash, "visual_repetition": repetition,
            "approved_for_publication": False}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--midpoints-json", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    midpoints = json.loads(args.midpoints_json.read_text(encoding="utf-8"))
    print(json.dumps(create_scene_review_sheet(args.video, args.output, midpoints)))
