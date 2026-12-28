"""Create a review-only Cinetic creative handoff from an ASTRA scene plan.

This is a handoff exporter, not a renderer or publisher. It deliberately has no
network, credential, media-download, or YouTube integration.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re

SCHEMA = "astra.cinetic.handoff.v1"
DEFAULT_OUTPUT = {"width": 1080, "height": 1920, "fps": 30, "video_codec": "h264", "audio_codec": "aac"}


def _text(value, field, *, required=False, limit=4000):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{field}_must_be_text")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{field}_required")
    if len(value) > limit:
        raise ValueError(f"{field}_too_long")
    return value


def _sources(story):
    raw = story.get("sources", [])
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > 30:
        raise ValueError("sources_must_be_a_list_of_at_most_30")
    result = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"source_{index}_must_be_an_object")
        url = _text(item.get("url"), f"source_{index}_url", required=True, limit=2048)
        if not re.match(r"^https?://", url, flags=re.I):
            raise ValueError(f"source_{index}_url_must_be_http")
        result.append({
            "title": _text(item.get("title"), f"source_{index}_title", limit=500),
            "publisher": _text(item.get("publisher"), f"source_{index}_publisher", limit=200),
            "url": url,
            "published_at": _text(item.get("published_at"), f"source_{index}_published_at", limit=100),
            "verification_status": _text(item.get("verification_status"), f"source_{index}_verification_status", limit=100),
        })
    return result


def build_handoff(story, scene_plan, *, narration_path=None):
    if not isinstance(story, dict):
        raise ValueError("story_must_be_an_object")
    if not isinstance(scene_plan, list) or not scene_plan or len(scene_plan) > 30:
        raise ValueError("scene_plan_must_contain_1_to_30_scenes")

    scenes = []
    for index, raw in enumerate(scene_plan):
        if not isinstance(raw, dict):
            raise ValueError(f"scene_{index}_must_be_an_object")
        duration = raw.get("min_duration", raw.get("min_duration_seconds", 0))
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration < 0 or duration > 180:
            raise ValueError(f"scene_{index}_duration_invalid")
        scenes.append({
            "scene_id": f"scene-{index + 1:02d}",
            "source_scene_id": _text(raw.get("source_scene_id") or f"scene_{index + 1:02d}", f"scene_{index}_source_scene_id", required=True, limit=200),
            "headline": _text(raw.get("headline"), f"scene_{index}_headline", required=True),
            "narration": _text(raw.get("speech"), f"scene_{index}_speech", required=True),
            "visual_intent": _text(raw.get("visual"), f"scene_{index}_visual", required=True),
            "label": _text(raw.get("label"), f"scene_{index}_label", limit=500),
            "sub": _text(raw.get("sub"), f"scene_{index}_sub", limit=500),
            "minimum_duration_seconds": float(duration),
        })

    narration = None
    if narration_path is not None:
        narration = _text(str(narration_path), "narration_path", required=True, limit=2048)

    title = _text(story.get("title") or story.get("topic") or story.get("hook"), "story_title", required=True, limit=500)
    handoff = {
        "schema": SCHEMA,
        "status": "review_only_cinematic_handoff",
        "story": {
            "title": title,
            "genre": _text(story.get("genre"), "genre", limit=100),
            "hook": _text(story.get("hook"), "hook", limit=1000),
            "question": _text(story.get("question"), "question", limit=2000),
            "answer": _text(story.get("answer"), "answer", limit=4000),
            "sources": _sources(story),
        },
        "output": dict(DEFAULT_OUTPUT),
        "audio": {
            "narration_path": narration,
            "instruction": "Preserve ASTRA-approved narration and timing; do not synthesize a replacement voice.",
        },
        "scenes": scenes,
        "constraints": [
            "Portrait-first composition at 1080x1920 and 30 fps.",
            "Keep all essential typography and captions inside mobile-safe areas.",
            "Preserve approved factual claims, source references, and scene order.",
            "Use only local, licensed, or explicitly approved media and audio.",
            "Return an editable project/source plus a rendered MP4 and a concise asset-credit manifest.",
            "This handoff cannot approve, sign, queue, upload, or publish content.",
        ],
    }
    return handoff



def build_handoff_from_candidate(candidate, *, narration_path=None):
    """Adapt a real ASTRA review candidate into a Cinetic handoff without inventing visuals.

    ASTRA's current local generator supplies ordered narration beats, not authored
    art direction. Each visual_intent is therefore explicitly a direction for
    Cinetic to visualize the spoken beat literally; it is not represented as an
    existing or approved asset.
    """
    if not isinstance(candidate, dict):
        raise ValueError("candidate_must_be_an_object")
    for flag in ("approved", "production_ready", "published"):
        if candidate.get(flag) is not False:
            raise ValueError(f"review_candidate_requires_{flag}_false")
    raw_scenes = candidate.get("performance_scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes or len(raw_scenes) > 30:
        raise ValueError("candidate_performance_scenes_must_contain_1_to_30_scenes")
    scene_plan = []
    for index, scene in enumerate(raw_scenes, start=1):
        if not isinstance(scene, dict):
            raise ValueError(f"candidate_scene_{index}_must_be_an_object")
        speech = _text(scene.get("speech"), f"candidate_scene_{index}_speech", required=True)
        role = _text(scene.get("role"), f"candidate_scene_{index}_role", required=True, limit=100)
        scene_plan.append({
            "headline": role.replace("_", " ").upper(),
            "source_scene_id": _text(scene.get("scene_id") or scene.get("id") or f"scene_{index:02d}", f"candidate_scene_{index}_source_scene_id", required=True, limit=200),
            "speech": speech,
            "visual": (
                _text(scene.get("visual_prompt") or scene.get("visual"),
                      f"candidate_scene_{index}_visual_prompt", limit=2000)
                or (
                    "Create a literal, clearly readable visual that illustrates this spoken beat: "
                    + speech
                    + ". Do not add facts, people, locations, numbers, or events not stated in the approved story."
                )
            ),
            "label": role.replace("_", " ").upper(),
            "sub": _text(candidate.get("premise"), "candidate_premise", limit=1000),
            "min_duration": 0,
        })
    sources = candidate.get("research_sources", [])
    if sources is None:
        sources = []
    if not isinstance(sources, list):
        raise ValueError("candidate_research_sources_must_be_a_list")
    story = {
        "title": candidate.get("title"),
        "genre": candidate.get("lane") or candidate.get("structure_name") or "",
        "hook": scene_plan[0]["speech"],
        "question": candidate.get("question") or "",
        "answer": candidate.get("premise") or "",
        "sources": sources,
    }
    return build_handoff(story, scene_plan, narration_path=narration_path)

def render_brief(handoff):
    story = handoff["story"]
    lines = [
        "# ASTRA → Cinetic Studio creative handoff",
        "",
        f"**Working title:** {story['title']}",
        f"**Genre:** {story['genre'] or 'unspecified'}",
        "**Status:** Review-only. Do not publish.",
        "",
        "## Delivery target",
        "",
        "1080 × 1920 portrait, 30 fps, H.264 video, AAC audio. Compose for phone viewing from the first frame.",
        "",
        "## Creative and editorial constraints",
        "",
    ]
    lines.extend(f"- {item}" for item in handoff["constraints"])
    lines.extend(["", "## Approved story copy", "", f"**Hook:** {story['hook']}", f"**Question:** {story['question']}", f"**Answer:** {story['answer']}", "", "## Scene plan", ""])
    for scene in handoff["scenes"]:
        lines.extend([
            f"### {scene['scene_id']} — {scene['headline']}",
            f"- Narration: {scene['narration']}",
            f"- Visual intent: {scene['visual_intent']}",
            f"- Label: {scene['label']}",
            f"- Supporting text: {scene['sub']}",
            f"- Minimum duration: {scene['minimum_duration_seconds']:.2f}s (not final voice timing)",
            "",
        ])
    lines.extend(["## Sources", ""])
    if story["sources"]:
        for source in story["sources"]:
            lines.append(f"- [{source['title'] or source['publisher'] or source['url']}]({source['url']}) — {source['verification_status'] or 'verification status not supplied'}")
    else:
        lines.append("- No source records were supplied. Do not invent citations or facts.")
    lines.extend(["", "## Audio", "", f"- Existing ASTRA narration file: {handoff['audio']['narration_path'] or 'not attached'}", f"- {handoff['audio']['instruction']}", ""])
    return "\n".join(lines)


def write_handoff(story, scene_plan, output_dir, *, narration_path=None):
    destination = Path(output_dir)
    if destination.exists() and (destination / "cinetic-handoff.json").exists():
        raise FileExistsError("cinetic_handoff_already_exists")
    destination.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink():
        raise ValueError("output_directory_must_not_be_symlink")
    handoff = build_handoff(story, scene_plan, narration_path=narration_path)
    payload = json.dumps(handoff, ensure_ascii=False, indent=2) + "\n"
    json_path = destination / "cinetic-handoff.json"
    brief_path = destination / "CINETIC_BRIEF.md"
    for path in (json_path, brief_path):
        if path.exists() or path.is_symlink():
            raise FileExistsError("cinetic_handoff_output_exists")
    json_path.write_text(payload, encoding="utf-8")
    brief_path.write_text(render_brief(handoff), encoding="utf-8")
    return {"status": "review_only_handoff_created", "json": str(json_path), "brief": str(brief_path), "scene_count": len(handoff["scenes"]), "published": False}



def write_candidate_handoff(candidate, output_dir, *, narration_path=None):
    """Persist an ASTRA candidate as a review-only Cinetic handoff package."""
    destination = Path(output_dir)
    if destination.exists() and (destination / "cinetic-handoff.json").exists():
        raise FileExistsError("cinetic_handoff_already_exists")
    destination.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink():
        raise ValueError("output_directory_must_not_be_symlink")
    handoff = build_handoff_from_candidate(candidate, narration_path=narration_path)
    json_path = destination / "cinetic-handoff.json"
    brief_path = destination / "CINETIC_BRIEF.md"
    for path in (json_path, brief_path):
        if path.exists() or path.is_symlink():
            raise FileExistsError("cinetic_handoff_output_exists")
    json_path.write_text(json.dumps(handoff, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    brief_path.write_text(render_brief(handoff), encoding="utf-8")
    return {"status": "review_only_handoff_created", "json": str(json_path),
            "brief": str(brief_path), "scene_count": len(handoff["scenes"]), "published": False}

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--story-json", type=Path)
    parser.add_argument("--scene-plan-json", type=Path)
    parser.add_argument("--candidate-json", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--narration-path")
    args = parser.parse_args(argv)
    if args.candidate_json:
        if args.story_json or args.scene_plan_json:
            parser.error("--candidate-json cannot be combined with --story-json or --scene-plan-json")
        candidate = json.loads(args.candidate_json.read_text(encoding="utf-8"))
        result = write_candidate_handoff(candidate, args.output_dir, narration_path=args.narration_path)
    else:
        if not args.story_json or not args.scene_plan_json:
            parser.error("provide --candidate-json or both --story-json and --scene-plan-json")
        story = json.loads(args.story_json.read_text(encoding="utf-8"))
        plan = json.loads(args.scene_plan_json.read_text(encoding="utf-8"))
        result = write_handoff(story, plan, args.output_dir, narration_path=args.narration_path)
    print("ASTRA_CINETIC_HANDOFF=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
