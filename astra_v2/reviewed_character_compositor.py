"""Reviewed character foreground compositing with fail-closed asset validation."""
from astra.asset_library import draw_asset_for_scene


def draw_reviewed_character_overlay(image, shot, t=0.0):
    """Draw the exact approved transparent character over the existing scene."""
    asset_id = shot.get("character_artwork_asset_id")
    manifest = shot.get("character_artwork_manifest_path")
    if not asset_id or not manifest:
        raise ValueError("reviewed_character_binding_required")
    character_scene = {
        **shot,
        "artwork_asset_id": asset_id,
        "artwork_manifest_path": manifest,
    }
    if not draw_asset_for_scene(image, character_scene, t,
                                manifest_path=manifest):
        raise ValueError("reviewed_character_asset_unavailable_or_invalid")
    return image
