"""Offline story-to-art inspection; review-only, never uploads or publishes videos.

Use the production compositor's scene taxonomy and verified asset selector,
not raw free-text tags which can disagree with actual Studio backgrounds.
This inspector does not run Studio planning, prove compositing, or approve art.
"""
import json
from pathlib import Path
from astra_v2.expandable_story_system import candidate_briefs, load_families
from astra_v2.scene_aware_story_drafts import draft_story
from astra_v2.illustrated_asset_validation import validate_library
from astra_v2.quality_asset_selector import select_assets
from astra_v2.visual_artifact_backdrop import analyze_story_scene


def _pending_review_backgrounds(root, scene, video_format, report, manifest, *, limit=5):
    """Return integrity-verified review candidates without making them renderable.

    This deliberately does not call the production selector with relaxed
    approval rules. Pending-review IDs are surfaced only for human inspection.
    """
    verified = {asset["id"]: asset for asset in report["assets"]}
    rows = []
    for entry in manifest["assets"]:
        asset_id = entry.get("id") if isinstance(entry, dict) else None
        if not asset_id or asset_id not in verified:
            continue
        # The immutable procedural pack predates an explicit status field.
        # Treat a missing status as pending review, never as approved.
        if entry.get("kind") != "background" or entry.get("status") not in (None, "", "pending_review"):
            continue
        if scene not in {str(tag).lower() for tag in entry.get("tags", [])}:
            continue
        width, height = verified[asset_id]["dimensions"]
        if video_format == "shorts" and width >= height:
            continue
        if video_format == "long" and width <= height:
            continue
        rows.append({
            "id": asset_id,
            "sha256": verified[asset_id]["sha256"],
            "path": verified[asset_id]["path"],
            "status": entry.get("status") or "pending_review",
        })
    rows.sort(key=lambda row: row["id"])
    return rows[:max(0, limit)]


def inspect_story_assets(story, asset_root, *, video_format="shorts"):
    """Check approved matches and separately surface pending human-review art."""
    if video_format not in ("shorts", "long"):
        raise ValueError("invalid video format")
    if not isinstance(story, dict):
        raise ValueError("story must be a dictionary")
    beats = story.get("story_beats") or []
    if not isinstance(beats, (list, tuple)):
        raise ValueError("story_beats must be a list")
    root = Path(asset_root)
    pack_present = (root / "art" / "manifest.json").is_file()
    review_report = validate_library(root) if pack_present else None
    review_manifest = (json.loads((root / "art" / "manifest.json").read_text(encoding="utf-8"))
                       if pack_present else None)
    found_by_scene = {}
    review_by_scene = {}
    rows = []
    for index, beat in enumerate(beats, 1):
        if not isinstance(beat, dict):
            raise ValueError("each story beat must be a dictionary")
        shot = dict(beat)
        if not shot.get("story_environment") and story.get("story_environment"):
            shot["story_environment"] = story["story_environment"]
        analysis = analyze_story_scene(shot)
        scene = analysis["scene"]
        if not pack_present:
            matches, review, reason = [], [], "verified_asset_pack_missing"
        elif scene is None:
            matches, review, reason = [], [], "scene_unresolved"
        else:
            if scene not in found_by_scene:
                found_by_scene[scene] = select_assets(
                    root, kind="background", tags=(scene,),
                    video_format=video_format, limit=3)
                review_by_scene[scene] = _pending_review_backgrounds(
                    root, scene, video_format, review_report, review_manifest, limit=5)
            matches = found_by_scene[scene]
            review = review_by_scene[scene]
            reason = None if matches else "no_approved_background"
        rows.append({
            "shot": index,
            "setting": shot.get("story_environment"),
            "scene": scene,
            "scene_source": analysis["source_field"],
            "candidate_asset_ids": [asset["id"] for asset in matches],
            "has_verified_match": bool(matches),
            "review_candidate_asset_ids": [asset["id"] for asset in review],
            "review_candidate_hashes": {asset["id"]: asset["sha256"] for asset in review},
            "review_candidates_pending_human_approval": bool(review),
            "reason": reason,
        })
    return {
        "content_id": story.get("content_id"),
        "video_format": video_format,
        "shot_count": len(rows),
        "matched_shots": sum(row["has_verified_match"] for row in rows),
        "reviewable_shots": sum(row["review_candidates_pending_human_approval"] for row in rows),
        "all_shots_matched": bool(rows) and all(row["has_verified_match"] for row in rows),
        "shots": rows,
        "semantic_quality": "not_verified",
        "approved_for_publication": False,
    }


def prepare_story_candidates(seed, count, *, settings, protagonists, goals, conflicts, twists):
    """Connect concept planning to scene-aware drafts without publication side effects."""
    concepts = candidate_briefs(seed, count, families=load_families(),
                                settings=settings, protagonists=protagonists,
                                goals=goals, conflicts=conflicts, twists=twists)
    for concept in concepts:
        yield draft_story(concept)
