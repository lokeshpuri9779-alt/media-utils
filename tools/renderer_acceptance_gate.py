"""Fail-closed acceptance gate for ASTRA-originated renderer artifacts.

This is a review gate only. It never renders, queues, signs, uploads, or publishes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path


_TIMESTAMP = re.compile(r"^(\d{2}):(\d{2}):(\d{2}),(\d{3})$")


def _srt_seconds(value: str) -> float | None:
    match = _TIMESTAMP.fullmatch(value)
    if not match:
        return None
    hours, minutes, seconds, millis = (int(part) for part in match.groups())
    if minutes >= 60 or seconds >= 60:
        return None
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def _validate_srt(path: Path, duration: float) -> str | None:
    """Validate cue structure, monotonic timing, nonempty text and media bounds."""
    try:
        content = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return "caption_sidecar_unreadable"
    blocks = [block.strip() for block in re.split(r"\r?\n\s*\r?\n", content) if block.strip()]
    if not blocks:
        return "caption_sidecar_invalid"
    previous_end = 0.0
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) < 3 or not lines[0].isdigit() or "-->" not in lines[1]:
            return "caption_sidecar_invalid"
        start_text, end_text = (part.strip() for part in lines[1].split("-->", 1))
        start, end = _srt_seconds(start_text), _srt_seconds(end_text)
        if start is None or end is None or end <= start or start < previous_end - 0.05:
            return "caption_timing_invalid"
        if end > duration + 0.25:
            return "caption_exceeds_video_duration"
        if not any(any(character.isalnum() for character in line) for line in lines[2:]):
            return "caption_text_missing"
        previous_end = end
    return None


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
    artifact_digest = None
    if not artifact.is_file() or artifact.stat().st_size <= 10_000:
        issues.append("rendered_artifact_missing_or_too_small")
    else:
        artifact_digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    expected_digest = manifest.get("artifact_sha256")
    if not isinstance(expected_digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_digest):
        issues.append("artifact_sha256_required")
    elif artifact_digest is not None and artifact_digest.lower() != expected_digest.lower():
        issues.append("artifact_sha256_mismatch")

    try:
        duration = float((probe.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    if duration <= 0:
        issues.append("positive_duration_required")
    elif duration >= 60:
        issues.append("short_duration_must_be_strictly_under_60_seconds")

    caption_mode = manifest.get("caption_mode")
    if caption_mode not in {"burned_in", "sidecar"}:
        issues.append("caption_mode_must_be_burned_in_or_sidecar")
    if caption_mode == "sidecar":
        caption_path = manifest.get("captions_path")
        sidecar = Path(caption_path) if isinstance(caption_path, str) and caption_path else None
        if sidecar is None or not sidecar.is_file():
            issues.append("caption_sidecar_missing")
        elif sidecar.suffix.lower() != ".srt" or sidecar.stat().st_size == 0:
            issues.append("caption_sidecar_invalid")
        else:
            caption_issue = _validate_srt(sidecar, duration)
            if caption_issue:
                issues.append(caption_issue)

    sources = manifest.get("sources")
    editorial = manifest.get("editorial_evidence") or {}
    creative_source_exempt = (
        manifest.get("source_policy") == "creative_nonfactual_exempt"
        and editorial.get("classification") == "creative_lane"
        and editorial.get("source_context_status") == "not_applicable"
        and editorial.get("human_fact_check_required") is False
        and editorial.get("publication_blocked") is False
    )
    if not isinstance(sources, list):
        issues.append("source_list_required")
    elif not sources and not creative_source_exempt:
        issues.append("source_provenance_required")
    elif any(not isinstance(x, dict) or not x.get("url") or not x.get("title")
             or not str(x.get("url")).lower().startswith(("https://", "http://"))
             for x in sources):
        issues.append("each_source_requires_title_and_http_url")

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
            "source_policy": manifest.get("source_policy", "required"),
            "artifact_sha256": artifact_digest,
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
