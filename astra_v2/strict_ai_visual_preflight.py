"""Fail-closed preflight for explicitly required AI-generated story visuals.

Renderer-validated built-in Studio scenes do not require an AI-art manifest.
When a story explicitly requires reviewed AI artwork, the full scene manifest
remains mandatory and is independently checked by the renderer.
"""
from __future__ import annotations
import os


def require_reviewed_story_art(story, *, environ=None):
    env = os.environ if environ is None else environ
    if env.get("ASTRA_REQUIRE_REVIEWED_AI_VISUALS", "0") != "1":
        return False
    if not isinstance(story, dict):
        raise ValueError("story_required_for_strict_visuals")
    if story.get("genre") != "fiction":
        return False

    # A supplied manifest is always passed to the renderer for exact
    # content/scene/hash/approval validation, whether or not the story flag
    # was set. Never treat its mere presence as proof of approval here.
    manifest = story.get("reviewed_art_manifest")
    requires_reviewed_art = story.get("requires_reviewed_ai_visuals") is True
    if not requires_reviewed_art and not manifest:
        # The exemption is safe only when the publication workflow has enabled
        # the unified renderer, whose publication-boundary check validates
        # every authored shot. Without that independent check, fail closed.
        if env.get("ASTRA_UNIFIED_STORY_ENGINE", "0") != "1":
            raise ValueError("reviewed_ai_visual_manifest_required")
        return False
    if not manifest:
        raise ValueError("reviewed_ai_visual_manifest_required")
    if not story.get("content_id"):
        raise ValueError("story_content_identity_required")
    # The renderer's bind_reviewed_scenes independently verifies exact scene
    # identity, coverage and approved asset metadata. No bypass is allowed.
    return True
