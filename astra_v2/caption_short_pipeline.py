"""Offline ASTRA pipeline: review-only story JSON -> narrated MP4.

This is a local operator-invoked workflow. It does not upload or publish.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def scene_narrations_from_candidate(candidate: dict) -> list[dict]:
    """Preserve source-scene identity alongside each spoken narration segment."""
    if not isinstance(candidate, dict):
        raise ValueError("Candidate must be a JSON object")
    for flag in ("approved", "production_ready", "published"):
        if candidate.get(flag) is not False:
            raise ValueError(f"Review pipeline requires {flag}=false explicitly")
    scenes = candidate.get("performance_scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("Expected one or more performance scenes")
    result = []
    used_ids = set()
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise ValueError(f"Scene {index} must be an object")
        speech = " ".join(str(scene.get("speech") or scene.get("narration") or "").split())
        if not speech:
            continue
        raw_id = scene.get("scene_id") or scene.get("id") or f"scene_{index:02d}"
        scene_id = str(raw_id).strip()
        if not scene_id or scene_id in used_ids:
            raise ValueError(f"Scene {index} has a missing or duplicate scene identifier")
        used_ids.add(scene_id)
        result.append({"scene_index": index, "scene_id": scene_id, "text": speech})
    if not result:
        raise ValueError("at least one scene must contain spoken narration")
    return result


def narration_from_candidate(candidate: dict) -> str:
    """Extract spoken lines from any supported lane-specific candidate in order."""
    return " ".join(row["text"] for row in scene_narrations_from_candidate(candidate))


def _write_review_report(output_path: str, report: dict) -> dict:
    report_path = Path(output_path).with_suffix(".review.json")
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")
    return report



def _write_scene_caption_manifest(output_path: str, report: dict) -> dict:
    """Export the exact Studio scene timeline for an opt-in downstream renderer."""
    scenes = report.get("scenes")
    qa = report.get("caption_qa") or {}
    if (report.get("fps") != 30 or qa.get("status") != "pass"
            or qa.get("burned_in") is not True or not isinstance(scenes, list)
            or not scenes):
        raise ValueError("studio_scene_caption_manifest_prerequisites_failed")
    rows = []
    seen = set()
    previous_end = 0.0
    for index, scene in enumerate(scenes, start=1):
        scene_id = str(scene.get("source_scene_id") or "").strip()
        caption = " ".join(str(scene.get("speech") or "").split())
        start, end = float(scene.get("start", -1)), float(scene.get("end", -1))
        if (not scene_id or scene_id in seen or not caption or start < previous_end - 0.01
                or end <= start or end > float(report.get("duration", 0)) + 0.25):
            raise ValueError(f"studio_scene_caption_timeline_invalid_{index}")
        seen.add(scene_id)
        rows.append({"start": start, "end": end, "caption": caption, "scene_id": scene_id})
        previous_end = end
    manifest = {
        "schema_version": 1,
        "source_renderer": report.get("renderer"),
        "fps": 30,
        "source_video_sha256": hashlib.sha256(Path(output_path).read_bytes()).hexdigest(),
        "burned_in": True,
        "caption_coverage_complete": qa.get("covered_scenes") == qa.get("scene_count"),
        "scene_caption_coverage_complete": len(rows) == qa.get("scene_count"),
        "captions": rows,
    }
    if not manifest["caption_coverage_complete"] or not manifest["scene_caption_coverage_complete"]:
        raise ValueError("studio_scene_caption_coverage_incomplete")
    destination = Path(output_path).with_suffix(".captions.json")
    destination.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    return {"path": str(destination), "scene_count": len(rows), "fps": 30}


def _build_performance_story_review(candidate: dict, source: Path, output_path: str,
                                    voice: str, speed: float) -> dict:
    """Render a validated performance story through Studio without approval side effects."""
    from astra_v2.caption_duration_profiles import (
        PUBLISHER_ANY_DURATION, profile_for, validate_duration_profile,
    )
    from astra_v2.performance_short_contract import (
        renderer_outline_from_story, validate_rendered_duration, validate_short_outline,
    )

    for flag in ("approved", "production_ready", "published",
                 "eligible_for_automatic_publishing"):
        if candidate.get(flag) is not False:
            raise ValueError(f"Performance review requires {flag}=false explicitly")
    if candidate.get("kind") != "performance_short_candidate":
        raise ValueError("Unsupported performance candidate kind")
    if candidate.get("format_profile") not in {
        "shorts_v2_7scene", "shorts_v3_flexible_scene"
    }:
        raise ValueError("Unsupported performance format profile")
    question = " ".join(str(candidate.get("question") or "").split())
    if not question:
        raise ValueError("Candidate must include an audience engagement question")

    outline = renderer_outline_from_story(candidate)
    validation = validate_short_outline(outline)
    if not validation.get("valid"):
        raise ValueError("Performance story failed the Studio scene contract")

    render_candidate = json.loads(json.dumps(candidate))
    scenes = render_candidate["performance_scenes"]
    final_speech = " ".join(str(scenes[-1].get("speech") or "").split())
    if question.casefold() not in final_speech.casefold():
        scenes[-1]["speech"] = (final_speech.rstrip() + " " + question).strip()
    render_candidate["voice_profile"] = voice
    render_candidate["voice_speed"] = float(speed)

    from studio_renderer import render_short
    result = render_short(render_candidate, output_path)
    caption_qa = result.get("caption_qa") or {}
    if caption_qa.get("status") != "pass":
        raise ValueError("Studio burned-in caption QA did not pass")
    duration = result.get("duration")
    validate_rendered_duration(duration)
    duration_candidate = dict(candidate)
    duration_candidate.setdefault("caption_duration_profile", PUBLISHER_ANY_DURATION)
    duration_check = validate_duration_profile(duration_candidate, duration)
    if not duration_check["within_profile"]:
        raise ValueError("Encoded Studio render is outside its declared duration profile")

    from astra_v2.caption_only_renderer import _verify_mp4_streams
    _verify_mp4_streams(Path(output_path))
    caption_manifest = _write_scene_caption_manifest(output_path, result)
    report = {
        "schema_version": 2,
        "caption_manifest": caption_manifest,
        "candidate_id": candidate.get("content_id") or candidate.get("candidate_id"),
        "title": candidate.get("title"),
        "source": str(source),
        "render_path": "studio_performance_story",
        "scene_count": len(scenes),
        "caption_duration_profile": duration_check["profile"],
        "duration_profile_check": duration_check,
        "render": result,
        "approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "published": False,
        "next_action": "human_review",
    }
    return _write_review_report(output_path, report)


def build(candidate_path: str, output_path: str, voice: str = "af_heart",
          speed: float = 0.95) -> dict:
    source = Path(candidate_path)
    candidate = json.loads(source.read_text(encoding="utf-8"))
    if candidate.get("format_profile") in {
        "shorts_v2_7scene", "shorts_v3_flexible_scene"
    }:
        return _build_performance_story_review(candidate, source, output_path, voice, speed)

    scene_narrations = scene_narrations_from_candidate(candidate)
    narration = " ".join(row["text"] for row in scene_narrations)
    from astra_v2.caption_only_renderer import render_caption_video
    from astra_v2.caption_duration_profiles import PUBLISHER_ANY_DURATION, profile_for
    duration_profile = profile_for(candidate) if "caption_duration_profile" in candidate else PUBLISHER_ANY_DURATION
    result = render_caption_video(narration, output_path, voice=voice, speed=speed,
                                  duration_profile=duration_profile, caption_style="varied",
                                  scene_narrations=scene_narrations,
                                  visual_asset_namespace=str(candidate.get("content_id") or candidate.get("candidate_id") or ""))
    report = {
        "schema_version": 1,
        "candidate_id": candidate.get("content_id") or candidate.get("candidate_id"),
        "title": candidate.get("title"),
        "source": str(source),
        "narration_characters": len(narration),
        "render": result,
        "approved": False,
        "production_ready": False,
        "published": False,
        "next_action": "human_review",
    }
    return _write_review_report(output_path, report)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, help="Review-only candidate JSON")
    parser.add_argument("--output", required=True, help="Output MP4 path")
    parser.add_argument("--voice", default="af_heart")
    parser.add_argument("--speed", type=float, default=0.95)
    args = parser.parse_args(argv)
    print(json.dumps(build(args.candidate, args.output, args.voice, args.speed),
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
