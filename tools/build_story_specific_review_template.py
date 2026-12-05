"""Build a story-specific review template with authored and canonical scene IDs.

This is a handoff aid only. It never creates an archive receipt or approves
semantic fit, continuity, production use, or publication.
"""
import argparse
import json
from pathlib import Path


def _scene_identity(story, scene_count):
    beats = story.get("story_beats")
    if isinstance(beats, list) and beats:
        authored = []
        for beat in beats:
            if not isinstance(beat, dict):
                raise ValueError("invalid_story_beat")
            scene_id = beat.get("scene_id")
            if not isinstance(scene_id, str) or not scene_id.strip():
                raise ValueError("authored_scene_id_required")
            authored.append(scene_id)
        if len(set(authored)) != len(authored):
            raise ValueError("duplicate_authored_scene_id")
        if scene_count is not None and scene_count != len(authored):
            raise ValueError("scene_count_does_not_match_story")
        return {f"{i:03d}": scene_id for i, scene_id in enumerate(authored, 1)}
    if not isinstance(scene_count, int) or isinstance(scene_count, bool) or scene_count < 1:
        raise ValueError("story_scene_plan_required")
    return {f"{i:03d}": f"{i:03d}" for i in range(1, scene_count + 1)}


def build_story_review_template(story, visual_receipt, mapping, scene_count=None):
    if not isinstance(story, dict):
        raise ValueError("invalid_story")
    content_id = story.get("content_id")
    if not isinstance(content_id, str) or not content_id.strip():
        raise ValueError("story_content_id_required")
    if (not isinstance(visual_receipt, dict)
            or visual_receipt.get("schema") != "astra.visual.asset.review-receipt.v1"
            or visual_receipt.get("human_visual_decisions_validated") is not True
            or visual_receipt.get("production_approval") is not False
            or visual_receipt.get("publication_approval") is not False
            or visual_receipt.get("manifest_modified") is not False
            or not isinstance(visual_receipt.get("assets"), list)):
        raise ValueError("invalid_visual_review_receipt")
    if not isinstance(mapping, dict):
        raise ValueError("explicit_asset_scene_mapping_required")

    canonical_to_authored = _scene_identity(story, scene_count)
    authored_to_canonical = {v: k for k, v in canonical_to_authored.items()}
    decisions = {}
    for row in visual_receipt["assets"]:
        if not isinstance(row, dict):
            raise ValueError("invalid_visual_receipt_asset")
        asset_id, digest = row.get("asset_id"), row.get("sha256")
        if (not isinstance(asset_id, str) or not asset_id or asset_id in decisions
                or not isinstance(digest, str) or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)
                or row.get("decision") not in ("approve", "reject")):
            raise ValueError("invalid_or_duplicate_visual_receipt_asset")
        decisions[asset_id] = row

    if any(asset_id not in decisions for asset_id in mapping):
        raise ValueError("mapping_contains_unknown_asset")
    if any(decisions[asset_id]["decision"] != "approve" for asset_id in mapping):
        raise ValueError("rejected_visual_asset_cannot_be_mapped")

    used_scenes = set()
    assets = []
    for asset_id in sorted(mapping):
        requested_scene = mapping[asset_id]
        if not isinstance(requested_scene, str):
            raise ValueError("mapping_contains_unknown_scene")
        scene_id = requested_scene if requested_scene in canonical_to_authored else authored_to_canonical.get(requested_scene)
        if scene_id is None:
            raise ValueError("mapping_contains_unknown_scene")
        if scene_id in used_scenes:
            raise ValueError("multiple_assets_mapped_to_same_scene")
        used_scenes.add(scene_id)
        decision = decisions[asset_id]
        assets.append({
            "asset_id": asset_id,
            "sha256": decision["sha256"],
            "story_content_id": content_id,
            "scene_id": scene_id,
            "authored_scene_id": canonical_to_authored[scene_id],
            "visual_review_decision": "approve",
            "semantic_match": None,
            "character_continuity": None,
            "story_specific_reviewer": "",
            "reviewed_at": "",
            "review_note": "",
            "story_specific_approved": False,
            "archive_eligible": False,
            "publication_approved": False,
        })

    required = set(canonical_to_authored)
    return {
        "schema": "astra.artwork.story-specific-review-template.v1",
        "story_content_id": content_id,
        "scene_count": len(required),
        "mapped_visual_assets": len(assets),
        "unmapped_scenes": [
            {"scene_id": scene_id, "authored_scene_id": canonical_to_authored[scene_id]}
            for scene_id in sorted(required - used_scenes)
        ],
        "assets": assets,
        "archive_receipt_created": False,
        "production_approval": False,
        "publication_approval": False,
        "manifest_modified": False,
        "instructions": (
            "Independently review each asset against its exact authored story scene. "
            "scene_id is the canonical renderer/archive ID; authored_scene_id preserves "
            "the source story ID. Visual approval does not establish semantic match or "
            "character continuity. This template is not an archive receipt and cannot "
            "be passed directly to production intake."
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--story", required=True, type=Path)
    parser.add_argument("--visual-receipt", required=True, type=Path)
    parser.add_argument("--mapping", required=True, type=Path)
    parser.add_argument("--scene-count", type=int)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build_story_review_template(
        json.loads(args.story.read_text(encoding="utf-8")),
        json.loads(args.visual_receipt.read_text(encoding="utf-8")),
        json.loads(args.mapping.read_text(encoding="utf-8")),
        args.scene_count,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    print(json.dumps({key: result[key] for key in (
        "story_content_id", "scene_count", "mapped_visual_assets",
        "unmapped_scenes", "archive_receipt_created", "production_approval",
        "publication_approval", "manifest_modified",
    )}, sort_keys=True))


if __name__ == "__main__":
    main()
