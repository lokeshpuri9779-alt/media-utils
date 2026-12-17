"""Explicit opt-in character approvals for the local serialized story source.

The registry starts empty. Only a deliberately reviewed entry with exact
series and character identity can enable character memory. Never infer
approval from a protagonist name or generated narration.
"""
import json
from pathlib import Path


def approved_character_metadata(story, registry_path="astra_v2/approved_series_characters.json"):
    if not isinstance(story, dict):
        return {}
    path = Path(registry_path)
    if not path.is_file():
        return {}
    registry = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(registry, dict) or registry.get("version") != 1:
        raise ValueError("invalid approved series character registry")
    entries = registry.get("characters")
    if not isinstance(entries, dict):
        raise ValueError("invalid approved character entries")
    series_id = story.get("series_id")
    record = entries.get(series_id)
    if record is None:
        return {}
    if not isinstance(record, dict) or record.get("approved") is not True:
        return {}
    character_id, name = record.get("character_id"), record.get("character_name")
    if not isinstance(character_id, str) or not character_id.strip():
        raise ValueError("approved character ID required")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("approved character name required")
    character_bible_id = record.get("character_bible_id")
    wardrobe_id = record.get("wardrobe_id")
    if not isinstance(character_bible_id, str) or not character_bible_id.strip():
        raise ValueError("approved character bible ID required")
    if not isinstance(wardrobe_id, str) or not wardrobe_id.strip():
        raise ValueError("approved wardrobe ID required")
    if name != story.get("protagonist_name"):
        raise ValueError("approved character name does not match story protagonist")
    cid = story.get("content_id")
    if not isinstance(cid, str) or not cid.startswith("rayvan-season-01-episode-"):
        raise ValueError("unrecognized approved episode identity")
    return {
        "character_id": character_id,
        "character_name": name,
        "character_approved": True,
        "character_bible_id": character_bible_id,
        "wardrobe_id": wardrobe_id,
        "character_episode": {"episode_id": cid},
    }


def approved_character_reference_manifest(
        story, registry_path="astra_v2/approved_series_characters.json"):
    """Return reference art only for the exact approved character in this story.

    The registry is the authority for character identity; an arbitrary
    character_bible_id in a reference_artwork map must never authorize art.
    Image path/hash integrity is checked later by the review-packet resolver.
    """
    metadata = approved_character_metadata(story, registry_path=registry_path)
    if not metadata:
        return None
    path = Path(registry_path)
    if not path.is_file():
        return None
    registry = json.loads(path.read_text(encoding="utf-8"))
    series = registry["characters"].get(story.get("series_id"), {})
    configured = series.get("reference_artwork", {})
    if not isinstance(configured, dict):
        raise ValueError("invalid approved reference artwork registry")
    bible_id = metadata["character_bible_id"]
    entry = configured.get(bible_id)
    if entry is None:
        return {}
    if not isinstance(entry, dict):
        raise ValueError("invalid approved reference artwork entry")
    relative, digest = entry.get("path"), entry.get("sha256")
    relative_path = Path(relative) if isinstance(relative, str) else None
    if (relative_path is None or not relative.strip()
            or relative_path.is_absolute()
            or any(part in ("", ".", "..") for part in relative_path.parts)
            or relative_path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp")
            or "\\" in relative
            or not isinstance(digest, str) or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)):
        raise ValueError("invalid approved reference artwork path or SHA256")
    return {bible_id: {"path": relative, "sha256": digest}}


def approved_wardrobe_reference_manifest(
        story, registry_path="astra_v2/approved_series_characters.json"):
    """Return wardrobe reference art only for the exact approved wardrobe ID."""
    metadata = approved_character_metadata(story, registry_path=registry_path)
    if not metadata:
        return None
    path = Path(registry_path)
    registry = json.loads(path.read_text(encoding="utf-8"))
    series = registry["characters"].get(story.get("series_id"), {})
    configured = series.get("wardrobe_reference_artwork", {})
    if not isinstance(configured, dict):
        raise ValueError("invalid approved wardrobe reference artwork registry")
    wardrobe_id = metadata["wardrobe_id"]
    entry = configured.get(wardrobe_id)
    if entry is None:
        return {}
    if not isinstance(entry, dict):
        raise ValueError("invalid approved wardrobe reference artwork entry")
    relative, digest = entry.get("path"), entry.get("sha256")
    relative_path = Path(relative) if isinstance(relative, str) else None
    if (relative_path is None or not relative.strip() or relative_path.is_absolute()
            or any(part in ("", ".", "..") for part in relative_path.parts)
            or relative_path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp")
            or "\\" in relative or not isinstance(digest, str) or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)):
        raise ValueError("invalid approved wardrobe reference artwork path or SHA256")
    return {wardrobe_id: {"path": relative, "sha256": digest}}
