"""Offline ASTRA pipeline: review-only story JSON -> narration + captions MP4.

This is a local operator-invoked workflow. It does not call Gemini, upload, or publish.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def narration_from_candidate(candidate: dict) -> str:
    """Extract spoken lines from any supported lane-specific candidate in order."""
    if not isinstance(candidate, dict):
        raise ValueError("Candidate must be a JSON object")
    for flag in ("approved", "production_ready", "published"):
        if candidate.get(flag) is not False:
            raise ValueError(f"Review pipeline requires {flag}=false explicitly")
    scenes = candidate.get("performance_scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("Expected one or more performance scenes")
    narration = []
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise ValueError(f"Scene {index} must be an object")
        speech = " ".join(str(scene.get("speech") or scene.get("narration") or "").split())
        if not speech:
            continue
        narration.append(speech)
    if not narration:
        raise ValueError("At least one scene must contain spoken narration")
    engagement_question = " ".join(str(candidate.get("question") or "").split())
    if engagement_question:
        if engagement_question.rstrip()[-1:] not in ".!?":
            engagement_question += "?"
        narration.append(engagement_question)
    return " ".join(narration)


def build(candidate_path: str, output_path: str, voice: str = "af_heart",
          speed: float = 1.15) -> dict:
    source = Path(candidate_path)
    candidate = json.loads(source.read_text(encoding="utf-8"))
    narration = narration_from_candidate(candidate)
    from astra_v2.caption_only_renderer import render_caption_video
    from astra_v2.caption_duration_profiles import PUBLISHER_ANY_DURATION, profile_for
    duration_profile = profile_for(candidate) if "caption_duration_profile" in candidate else PUBLISHER_ANY_DURATION
    result = render_caption_video(narration, output_path, voice=voice, speed=speed,
                                  duration_profile=duration_profile, caption_style="varied")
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
    parser.add_argument("--speed", type=float, default=1.15)
    args = parser.parse_args(argv)
    print(json.dumps(build(args.candidate, args.output, args.voice, args.speed),
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
