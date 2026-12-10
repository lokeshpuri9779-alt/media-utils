"""Opt-in reviewed-art manifest attachment for the existing production renderer.

No story approval, new renderer, or publisher bypass is performed here.
"""
import os
from pathlib import Path

from astra_v2.story_art_direction import (
    bind_reviewed_scenes, bind_reviewed_character_scenes,
)


def attach_reviewed_art(story, *, environ=None):
    env = os.environ if environ is None else environ
    path = env.get("ASTRA_PRELOAD_REVIEWED_ART_MANIFEST", "").strip()
    character_path = env.get(
        "ASTRA_PRELOAD_REVIEWED_CHARACTER_MANIFEST", ""
    ).strip()
    if not path and not character_path:
        return story
    if not isinstance(story, dict) or not story.get("content_id"):
        raise ValueError("reviewed_art_story_identity_required")
    beats = story.get("story_beats")
    if not isinstance(beats, list) or not beats:
        raise ValueError("reviewed_art_story_beats_required")
    result = dict(story)
    if character_path and not path:
        raise ValueError(
            "reviewed_character_requires_exact_background_manifest")
    if path:
        manifest = Path(path).resolve(strict=True)
        bound_backgrounds = bind_reviewed_scenes(
            beats, story["content_id"], manifest)
        result["reviewed_art_manifest"] = str(manifest)
    if character_path:
        character_manifest = Path(character_path).resolve(strict=True)
        # Validate the character/background ID+SHA pair before voice or render.
        bind_reviewed_character_scenes(
            bound_backgrounds, story["content_id"], character_manifest
        )
        result["reviewed_character_art_manifest"] = str(character_manifest)
    return result
