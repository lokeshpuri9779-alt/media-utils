"""Read-only completeness audit for authored anthology illustration direction."""
import json

from astra_v2.anthology_stories import catalog


def audit_story(story):
    """Return concrete missing authoring fields; never infer or repair artwork."""
    gaps = []
    identity = story.get("content_id") or story.get("title") or "unknown"
    bible = story.get("visual_bible")
    if not isinstance(bible, dict) or not bible:
        gaps.append({"scope": "story", "field": "visual_bible",
                     "reason": "missing_complete_visual_bible"})
    for field in ("story_environment", "story_cast"):
        value = story.get(field)
        if not value:
            gaps.append({"scope": "story", "field": field,
                         "reason": "missing_authored_continuity_reference"})
    beats = story.get("story_beats")
    if not isinstance(beats, list) or not beats:
        gaps.append({"scope": "story", "field": "story_beats",
                     "reason": "missing_story_beats"})
        beats = []
    for index, beat in enumerate(beats, start=1):
        if not isinstance(beat, dict):
            gaps.append({"scope": "scene", "scene_id": f"{index:03d}",
                         "field": "scene", "reason": "invalid_scene_record"})
            continue
        for field in ("visual_prompt", "scene_environment"):
            if not isinstance(beat.get(field), str) or not beat[field].strip():
                gaps.append({"scope": "scene", "scene_id": f"{index:03d}",
                             "field": field,
                             "reason": "missing_scene_specific_authored_direction"})
    return {
        "content_id": identity,
        "title": story.get("title", ""),
        "scene_count": len(beats),
        "gap_count": len(gaps),
        "gaps": gaps,
        "art_direction_complete": not gaps,
        "artwork_approved": False,
        "publication_approved": False,
    }


def audit_catalog(stories=None):
    """Audit the current anthology catalog without changing its source records."""
    records = catalog() if stories is None else stories
    results = [audit_story(story) for story in records]
    return {
        "story_count": len(results),
        "complete_story_count": sum(row["art_direction_complete"] for row in results),
        "blocked_story_count": sum(not row["art_direction_complete"] for row in results),
        "missing_visual_bible_count": sum(
            any(gap["field"] == "visual_bible" for gap in row["gaps"])
            for row in results),
        "missing_scene_prompt_count": sum(
            gap["field"] == "visual_prompt"
            for row in results for gap in row["gaps"]),
        "stories": results,
        "artwork_approved": False,
        "publication_approved": False,
    }


def main():
    """Print a machine-readable audit report; perform no writes or approvals."""
    print(json.dumps(audit_catalog(), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
