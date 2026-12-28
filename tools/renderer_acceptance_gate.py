"""Fail-closed acceptance gate for ASTRA-originated renderer artifacts.

This is a review gate only. It never renders, queues, signs, uploads, or publishes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def evaluate(probe: dict, manifest: dict, artifact_path: str | Path) -> dict:
    issues: list[str] = []
    streams = probe.get("streams") or []
    videos = [s for s in streams if s.get("codec_type") == "video"]
    audios = [s for s in streams if s.get("codec_type") == "audio"]
    if len(videos) != 1:
        issues.append("exactly_one_video_stream_required")
        video = {}
    else:
        video = videos[0]
    if video.get("codec_name") != "h264":
        issues.append("h264_video_required")
    if (video.get("width"), video.get("height")) != (1080, 1920):
        issues.append("portrait_1080x1920_required")
    if video.get("pix_fmt") != "yuv420p":
        issues.append("yuv420p_required")
    rate = str(video.get("avg_frame_rate") or video.get("r_frame_rate") or "")
    if rate not in {"30/1", "30"}:
        issues.append("30fps_required")
    if not audios:
        issues.append("narration_audio_stream_required")
    elif not any(s.get("codec_name") in {"aac", "mp3", "opus"} for s in audios):
        issues.append("supported_audio_codec_required")

    artifact = Path(artifact_path)
    if not artifact.is_file() or artifact.stat().st_size <= 10_000:
        issues.append("rendered_artifact_missing_or_too_small")

    try:
        duration = float((probe.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    if duration <= 0:
        issues.append("positive_duration_required")

    caption_path = manifest.get("captions_path")
    caption_mode = manifest.get("caption_mode")
    if caption_mode not in {"burned_in", "sidecar"}:
        issues.append("caption_mode_must_be_burned_in_or_sidecar")
    if caption_mode == "sidecar":
        sidecar = Path(caption_path) if caption_path else None
        if sidecar is None or not sidecar.is_file():
            issues.append("caption_sidecar_missing")
        elif sidecar.suffix.lower() != ".srt" or sidecar.stat().st_size == 0:
            issues.append("caption_sidecar_invalid")

    sources = manifest.get("sources")
    if not isinstance(sources, list) or not sources:
        issues.append("source_provenance_required")
    elif any(not isinstance(x, dict) or not x.get("url") or not x.get("title") for x in sources):
        issues.append("each_source_requires_title_and_url")

    if not manifest.get("story_id"):
        issues.append("astra_story_id_required")
    if not manifest.get("renderer"):
        issues.append("renderer_identity_required")

    return {
        "status": "pass" if not issues else "review_blocked",
        "eligible_for_review": not issues,
        "eligible_for_publish": False,
        "issues": issues,
        "measurements": {
            "duration_seconds": duration,
            "width": video.get("width"),
            "height": video.get("height"),
            "fps": rate,
            "video_codec": video.get("codec_name"),
            "audio_stream_count": len(audios),
            "caption_mode": caption_mode,
            "source_count": len(sources) if isinstance(sources, list) else 0,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = evaluate(
        json.loads(args.probe.read_text(encoding="utf-8")),
        json.loads(args.manifest.read_text(encoding="utf-8")),
        args.artifact,
    )
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered)
    if result["status"] != "pass":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
