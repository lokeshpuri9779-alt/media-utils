"""Reviewed character foreground compositing with exact background-pair validation."""
from astra.asset_library import draw_asset_for_scene, load_assets


def draw_reviewed_character_overlay(image, shot, t=0.0):
    """Draw a sprite only over the exact approved background reviewed with it."""
    asset_id = shot.get("character_artwork_asset_id")
    manifest = shot.get("character_artwork_manifest_path")
    background_id = shot.get("artwork_asset_id")
    background_manifest = shot.get("artwork_manifest_path")
    attested_id = shot.get("character_background_artwork_asset_id")
    attested_sha = shot.get("character_background_sha256")
    attested_manifest = shot.get("character_background_manifest_path")
    if not all((asset_id, manifest, background_id, background_manifest,
                attested_id, attested_sha, attested_manifest)):
        raise ValueError("reviewed_character_background_pair_required")
    if (background_id != attested_id
            or str(background_manifest) != str(attested_manifest)):
        raise ValueError("reviewed_character_background_binding_mismatch")
    matches = [asset for asset in load_assets(background_manifest)
               if asset.get("id") == background_id
               and asset.get("story_content_id") == shot.get("story_content_id")
               and asset.get("scene_id") == shot.get("scene_id")
               and asset.get("category") == "background"
               and asset.get("sha256") == attested_sha]
    if len(matches) != 1:
        raise ValueError("reviewed_character_background_digest_mismatch")
    character_scene = {
        **shot,
        "artwork_asset_id": asset_id,
        "artwork_manifest_path": manifest,
    }
    if not draw_asset_for_scene(image, character_scene, t,
                                manifest_path=manifest):
        raise ValueError("reviewed_character_asset_unavailable_or_invalid")
    return image
