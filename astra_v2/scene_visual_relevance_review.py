"""Human-review evidence for storyboard-to-shot visual relevance.

This module deliberately does not infer semantic image content from filenames,
tags, lexical overlap, or compositor metadata. It packages the comparison
context and flags missing evidence for a reviewer; it never approves visuals.
"""
from __future__ import annotations

from astra_v2.visual_artifact_backdrop import analyze_story_scene


def _bounded(value, limit=600):
    return value.strip()[:limit] if isinstance(value, str) else ""


def build_scene_visual_relevance_review(beat, shot):
    """Return a review-only comparison record; never an automated visual verdict."""
    beat = beat if isinstance(beat, dict) else {}
    shot = shot if isinstance(shot, dict) else None
    asset = shot.get("asset") if shot and isinstance(shot.get("asset"), dict) else {}
    asset_id = _bounded(asset.get("id"), 120)
    asset_path = _bounded(asset.get("path"), 240)
    asset_hash = _bounded(asset.get("sha256"), 64)
    hash_valid = (len(asset_hash) == 64
                  and all(char in "0123456789abcdef" for char in asset_hash))
    evidence_complete = bool(asset_id and asset_path and hash_valid)
    reasons = []
    narration_scene = analyze_story_scene({"speech": beat.get("speech")})["scene"]
    compositor_scene = _bounded(shot.get("scene"), 80) if shot else ""
    if shot is None:
        reasons.append("shot_not_aligned_to_story_beat")
    elif not evidence_complete:
        reasons.append("scene_specific_asset_provenance_incomplete")
    # Metadata conflict signal only; it makes no claim about decoded pixels.
    if narration_scene and compositor_scene and narration_scene != compositor_scene:
        reasons.append("narration_scene_compositor_scene_mismatch")
    return {
        "review_required": True,
        "status": ("evidence_attached_pending_human_comparison"
                   if evidence_complete else "evidence_incomplete_pending_human_review"),
        "priority": "high" if reasons else "standard",
        "reason_codes": reasons,
        "comparison_context": {
            "narration": _bounded(beat.get("speech")),
            "authored_visual_intent": _bounded(
                beat.get("visual_prompt") or beat.get("visual_prompt_fallback")
            ),
            "planned_visual": _bounded(beat.get("planned_visual")),
            "planned_subject": _bounded(beat.get("planned_subject")),
            "compositor_scene": compositor_scene,
            "narration_scene_hint": narration_scene,
            "compositor_scene_source": _bounded(shot.get("scene_source")) if shot else "",
            "compositor_matched_term": _bounded(shot.get("matched_term")) if shot else "",
            "asset_id": asset_id or None,
            "asset_path": asset_path or None,
            "asset_sha256": asset_hash if hash_valid else None,
        },
        "human_verdict": "pending",
        "verdict_scope": (
            "A reviewer must compare the decoded frame with the narration and authored "
            "visual intent. Asset metadata and text overlap do not establish what pixels depict."
        ),
        "automated_semantic_verdict": False,
        "publication_approval": False,
    }
