"""Read-only queue of authored stories needing visual scene review.

Renderer-incompatible scenes are emitted as scene-scoped art requests and,
when the renderer can resolve the exact shot plan, a complete bounded repair
packet. The queue never rewrites, approves, or publishes a story.
"""
import json
import os
import re
from pathlib import Path

from astra_v2.production_story_gate import candidate_issues
from astra_v2.proposal_history import load_history
from astra_v2.story_forge import catalog

MAX_REVIEW_ROWS = 500
_SHOT_NUMBER = re.compile(r"\\bshot\\s+(\\d+)\\b", re.I)


def _scene_art_request(story, issue):
    match = _SHOT_NUMBER.search(issue)
    shot_number = int(match.group(1)) if match else None
    beats = story.get("story_beats") if isinstance(story.get("story_beats"), list) else []
    beat = (beats[shot_number - 1] if shot_number and shot_number <= len(beats)
            and isinstance(beats[shot_number - 1], dict) else {})
    return {
        "shot": shot_number,
        "reason": issue[:400],
        "scene_id": str(beat.get("scene_id") or (f"scene-{shot_number}" if shot_number else ""))[:100],
        "subject": str(beat.get("story_subject") or beat.get("subject") or "")[:100],
        "visual": str(beat.get("visual") or "")[:100],
        "action": str(beat.get("action") or beat.get("story_action") or "")[:240],
        "speech": str(beat.get("speech") or "")[:400],
        "visual_prompt": str(beat.get("visual_prompt") or "")[:500],
        "environment": str(beat.get("story_environment") or beat.get("environment") or "")[:120],
        "asset_scope": "exact_story_and_scene_required",
        "publication_approval": False,
    }


def _repair_packet(story, issue):
    """Build the full exact-shot context without changing approval state."""
    if not isinstance(issue, str) or not issue.startswith("publication_renderer_incompatible:"):
        return None
    # renderer_repair_queue accepts the canonical rejection prefix without the
    # publication gate's namespace prefix.
    rejection = issue[len("publication_"):]
    try:
        from astra_v2.renderer_repair_queue import build_renderer_repair_gap
        packet = build_renderer_repair_gap(story, rejection)
    except (ImportError, KeyError, TypeError, ValueError):
        return None
    if not isinstance(packet, dict):
        return None
    # Explicitly reassert review-only semantics at this boundary.
    packet["publication_approval"] = False
    packet["semantic_quality"] = "not_verified"
    packet["repair_status"] = "manual_scene_and_art_review_required"
    return packet


def review_queue(publisher_path="astra_v2_state.json", story_path="astra_story_history.json"):
    for source in (publisher_path, story_path):
        if not Path(source).is_file() or not Path(source).stat().st_size:
            return {"status": "history_unavailable", "missing": str(source), "read_only": True}
    history = load_history(publisher_path, story_path)
    rows = []
    renderer_art_count = 0
    repair_packet_count = 0
    variety_count = 0
    for story in catalog(limit=100000):
        issues = candidate_issues(story, history)
        renderer_issues = [issue for issue in issues
                           if issue.startswith("publication_renderer_incompatible")]
        if renderer_issues:
            for issue in renderer_issues:
                if len(rows) >= MAX_REVIEW_ROWS:
                    break
                row = {
                    "review_type": "scene_art_required",
                    "content_id": story.get("content_id"),
                    "title": story.get("title"),
                    "issues": [issue],
                    "scene_art_request": _scene_art_request(story, issue),
                    "publication_approved_by_report": False,
                }
                packet = _repair_packet(story, issue)
                if packet is not None:
                    row["repair_packet"] = packet
                    repair_packet_count += 1
                rows.append(row)
                renderer_art_count += 1
        if "insufficient_visual_variety" in issues and len(rows) < MAX_REVIEW_ROWS:
            beats = story.get("story_beats") or []
            visuals = [str(beat.get("visual") or "") for beat in beats if isinstance(beat, dict)]
            rows.append({
                "review_type": "visual_variety",
                "content_id": story.get("content_id"),
                "title": story.get("title"),
                "issues": ["insufficient_visual_variety"],
                "distinct_visuals": len(set(visuals)),
                "scene_count": len(visuals),
                "visuals": visuals,
                "publication_approved_by_report": False,
            })
            variety_count += 1
        if len(rows) >= MAX_REVIEW_ROWS:
            break
    return {
        "status": "review_required" if rows else "clear",
        "history_records": len(history),
        "visual_review_count": len(rows),
        "renderer_art_request_count": renderer_art_count,
        "repair_packet_count": repair_packet_count,
        "visual_variety_review_count": variety_count,
        "max_rows": MAX_REVIEW_ROWS,
        "truncated": len(rows) >= MAX_REVIEW_ROWS,
        "stories": rows,
        "read_only": True,
        "publication_approval": False,
    }


if __name__ == "__main__":
    result = review_queue(
        os.getenv("ASTRA_PUBLISHER_STATE_PATH", "astra_v2_state.json"),
        os.getenv("ASTRA_STORY_HISTORY_PATH", "astra_story_history.json"))
    path = Path(os.getenv("ASTRA_VISUAL_REVIEW_REPORT", "runtime-health/visual_review_queue.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    print("ASTRA_VISUAL_REVIEW_QUEUE=" + json.dumps({
        k: v for k, v in result.items() if k != "stories"}, sort_keys=True))
