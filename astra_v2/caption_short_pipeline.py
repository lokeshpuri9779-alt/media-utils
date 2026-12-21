"""Offline ASTRA pipeline: review-only story JSON -> narration + captions MP4.

This is a local operator-invoked workflow. It does not call Gemini, upload, or publish.
"""
from __future__ import annotations

import argparse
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


def build(candidate_path: str, output_path: str, voice: str = "af_heart",
          speed: float = 0.95) -> dict:
    source = Path(candidate_path)
    candidate = json.loads(source.read_text(encoding="utf-8"))
    scene_narrations = scene_narrations_from_candidate(candidate)
    narration = " ".join(row["text"] for row in scene_narrations)
    from astra_v2.caption_only_renderer import render_caption_video
    from astra_v2.caption_duration_profiles import PUBLISHER_ANY_DURATION, profile_for
    duration_profile = profile_for(candidate) if "caption_duration_profile" in candidate else PUBLISHER_ANY_DURATION
    result = render_caption_video(narration, output_path, voice=voice, speed=speed,
                                  duration_profile=duration_profile, caption_style="varied",
                                  scene_narrations=scene_narrations)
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
    report_path = Path(output_path).with_suffix(".review.json")
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")
    return report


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
