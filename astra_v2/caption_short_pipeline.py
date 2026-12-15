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
    if not isinstance(scenes, list) or len(scenes) not in (4, 7):
        raise ValueError("Expected four compact-format scenes or seven story beats")
    # The generator has several distinct four-beat structures (puzzle, fact,
    # quiz, and news). Do not assume every four-scene candidate is a puzzle.
    # The lane metadata is emitted by the generator; retain puzzle fallback for
    # older review-only candidates that predate content_type.
    from astra_v2.github_local_story_generator import ROLES, STRUCTURES

    lane = str(candidate.get("content_type") or "")
    if lane:
        expected_roles = STRUCTURES.get(lane, ROLES)
    else:
        expected_roles = (
            ["challenge", "thinking_pause", "answer", "explanation"]
            if len(scenes) == 4 else ROLES
        )
    if len(expected_roles) != len(scenes):
        raise ValueError(f"Unsupported scene structure for content lane: {lane or 'legacy'}")
    narration = []
    seen_roles = set()
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict) or not str(scene.get("role") or "").strip():
            raise ValueError(f"Scene {index} must include a role")
        role = str(scene["role"]).strip()
        if role != expected_roles[index - 1]:
            raise ValueError(f"Scene {index} must have role {expected_roles[index - 1]}")
        if role in seen_roles:
            raise ValueError(f"Scene {index} repeats role {role}")
        seen_roles.add(role)
        speech = " ".join(str(scene.get("speech") or "").split())
        if not speech:
            raise ValueError(f"Scene {index} has no narration")
        narration.append(speech)
    engagement_question = " ".join(str(candidate.get("question") or "").split())
    if not engagement_question:
        raise ValueError("Candidate must include an audience engagement question")
    if engagement_question.rstrip()[-1:] not in ".!?":
        engagement_question += "?"
    narration.append(engagement_question)
    return " ".join(narration)


def _write_review_report(output_path: str, report: dict) -> dict:
    report_path = Path(output_path).with_suffix(".review.json")
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\\n",
                            encoding="utf-8")
    return report


def _build_performance_story_review(candidate: dict, source: Path, output_path: str,
                                    voice: str, speed: float) -> dict:
    """Render seven-scene fiction through Studio's moving visual compositor."""
    from astra_v2.caption_duration_profiles import (
        PUBLISHER_SHORT, profile_for, validate_duration_profile,
    )
    from astra_v2.performance_short_contract import (
        renderer_outline_from_story, validate_rendered_duration, validate_short_outline,
    )

    for flag in ("approved", "production_ready", "published",
                 "eligible_for_automatic_publishing"):
        if candidate.get(flag) is not False:
            raise ValueError(f"Performance review requires {flag}=false explicitly")
    if candidate.get("kind") != "performance_short_candidate":
        raise ValueError("Unsupported seven-scene candidate kind")
    if candidate.get("format_profile") != "shorts_v2_7scene":
        raise ValueError("Unsupported seven-scene format profile")
    if profile_for(candidate) != PUBLISHER_SHORT:
        raise ValueError("Seven-scene performance stories require publisher duration profile")
    question = " ".join(str(candidate.get("question") or "").split())
    if not question:
        raise ValueError("Candidate must include an audience engagement question")

    outline = renderer_outline_from_story(candidate)
    validation = validate_short_outline(outline)
    if not validation.get("valid"):
        raise ValueError("Performance story failed the seven-scene renderer contract")

    render_candidate = json.loads(json.dumps(candidate))
    scenes = render_candidate["performance_scenes"]
    final_speech = " ".join(str(scenes[-1].get("speech") or "").split())
    if question.casefold() not in final_speech.casefold():
        scenes[-1]["speech"] = (final_speech.rstrip() + " " + question).strip()
    render_candidate["voice_profile"] = voice
    render_candidate["voice_speed"] = float(speed)

    # This is the cinematic Studio renderer, not the static caption-frame renderer.
    from studio_renderer import render_short
    result = render_short(render_candidate, output_path)
    caption_qa = result.get("caption_qa") or {}
    if caption_qa.get("status") != "pass":
        raise ValueError("Studio burned-in caption QA did not pass")
    duration = result.get("duration")
    validate_rendered_duration(duration)
    duration_check = validate_duration_profile(candidate, duration)
    if not duration_check["within_profile"]:
        raise ValueError("Encoded Studio render is outside its declared duration profile")

    from astra_v2.caption_only_renderer import _verify_mp4_streams
    _verify_mp4_streams(Path(output_path))
    report = {
        "schema_version": 2,
        "candidate_id": candidate.get("content_id") or candidate.get("candidate_id"),
        "title": candidate.get("title"),
        "source": str(source),
        "render_path": "studio_cinematic_seven_scene",
        "caption_duration_profile": PUBLISHER_SHORT,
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
          speed: float = 1.04) -> dict:
    source = Path(candidate_path)
    candidate = json.loads(source.read_text(encoding="utf-8"))
    if candidate.get("format_profile") == "shorts_v2_7scene":
        return _build_performance_story_review(candidate, source, output_path, voice, speed)

    narration = narration_from_candidate(candidate)
    from astra_v2.caption_only_renderer import render_caption_video
    from astra_v2.caption_duration_profiles import LEGACY_REVIEW, profile_for
    duration_profile = profile_for(candidate) if "caption_duration_profile" in candidate else LEGACY_REVIEW
    result = render_caption_video(narration, output_path, voice=voice, speed=speed,
                                  duration_profile=duration_profile)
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
    parser.add_argument("--speed", type=float, default=1.04)
    args = parser.parse_args(argv)
    print(json.dumps(build(args.candidate, args.output, args.voice, args.speed),
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
