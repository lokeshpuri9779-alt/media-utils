"""Render the actual seven-scene performance candidate for review only.

This creates a real Studio/Kokoro MP4 and decoded per-scene contact sheet.
It never approves, queues, or publishes the candidate.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from studio_renderer import render_short
from astra_v2.scene_by_scene_frame_review import create_scene_review_sheet


def main() -> None:
    os.environ["ASTRA_UNIFIED_STORY_ENGINE"] = "1"
    source = Path("tests/fixtures/performance_short_preview.json")
    root = Path("runtime-health/seven-scene-review")
    root.mkdir(parents=True, exist_ok=True)
    story = json.loads(source.read_text(encoding="utf-8"))
    output = root / "seven-scene-performance-review.mp4"
    stills = root / "stills"

    report = render_short(story, output, still_dir=stills)
    scenes = report.get("scenes") or []
    if len(scenes) != 7:
        raise SystemExit(f"expected_seven_rendered_scenes_got_{len(scenes)}")
    if report.get("resolution") != [1080, 1920]:
        raise SystemExit("seven_scene_render_wrong_resolution")
    if report.get("caption_qa", {}).get("status") != "pass":
        raise SystemExit("seven_scene_caption_qa_failed")

    midpoints = []
    scene_receipt = []
    for index, scene in enumerate(scenes, 1):
        start = float(scene["start"])
        end = float(scene.get("end", start + float(scene["duration"])))
        if not end > start:
            raise SystemExit(f"invalid_scene_timing_{index}")
        midpoint = round((start + end) / 2, 3)
        midpoints.append(midpoint)
        scene_receipt.append({
            "scene_id": f"{index:03d}",
            "start_seconds": round(start, 3),
            "end_seconds": round(end, 3),
            "midpoint_seconds": midpoint,
            "narration": str(scene.get("speech") or ""),
            "voice_start_seconds": round(float(scene.get("voice_start", start)), 3),
        })

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(output)],
        check=True, capture_output=True, text=True, timeout=30,
    )
    media = json.loads(probe.stdout)
    streams = media.get("streams", [])
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    if not video or (video.get("width"), video.get("height")) != (1080, 1920):
        raise SystemExit("seven_scene_video_stream_invalid")
    if not audio:
        raise SystemExit("seven_scene_audio_stream_missing")

    evidence = create_scene_review_sheet(
        output, root / "seven-scene-contact-sheet.jpg", midpoints
    )
    result = {
        "schema_version": 1,
        "candidate": str(source),
        "title": story.get("title"),
        "content_id": story.get("content_id"),
        "renderer": report.get("renderer"),
        "scene_count": len(scenes),
        "duration_seconds": report.get("duration"),
        "resolution": report.get("resolution"),
        "fps": report.get("fps"),
        "audio_codec": audio.get("codec_name"),
        "video_sha256": evidence["source_mp4_sha256"],
        "decoded_scene_review": evidence,
        "scenes": scene_receipt,
        "semantic_quality": "not_verified",
        "human_visual_review_required": True,
        "approved_for_publication": False,
        "eligible_for_automatic_publishing": False,
        "published": False,
    }
    (root / "seven-scene-review.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print("ASTRA_SEVEN_SCENE_RENDER_REVIEW=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
