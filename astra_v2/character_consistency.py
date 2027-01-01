"""Deterministic character-consistency conditioning seam (seed + reference).

Prompt text alone does not condition an image provider on a recurring
character. This module derives a stable per-character seed from identity
attributes and describes, for reproducibility metadata, whether a seed /
reference image was actually applied by a provider or gracefully ignored.

It invents no artwork and approves nothing: a reference image is only ever
supplied by the caller (e.g. independently approved reference artwork, which
is currently empty in ``approved_series_characters.json``), and every asset
stays review-only under the existing safeguards.
"""
import hashlib
import json

SEED_DOMAIN = "astra-character-seed-v1"
# 31-bit range: accepted by Cloudflare Workers AI FLUX, Gemini
# generationConfig.seed and OpenAI-compatible ``seed`` fields alike.
MAX_SEED = 2 ** 31 - 1

# Identity attributes that define *who* the character is. Scene action,
# narration and other per-shot fields must never enter the seed, or the same
# character would drift between scenes.
IDENTITY_FIELDS = (
    "character_id",
    "character_bible_id",
    "character_name",
    "protagonist_name",
    "wardrobe_id",
    "species",
    "appearance",
    "visual_bible_characters",
)


def _normalize(value):
    if isinstance(value, str):
        return " ".join(value.strip().casefold().split())
    if isinstance(value, bool):
        raise ValueError("character identity attributes must not be boolean")
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, dict):
        return {str(key).strip().casefold(): _normalize(item)
                for key, item in sorted(value.items(), key=lambda kv: str(kv[0]).casefold())
                if _normalize(item) not in ("", None, {}, [])}
    if isinstance(value, (list, tuple)):
        return [_normalize(item) for item in value
                if _normalize(item) not in ("", None, {}, [])]
    raise ValueError("unsupported character identity attribute type: "
                     + type(value).__name__)


def canonical_identity(identity):
    """Normalized identity mapping; empty/blank attributes are dropped."""
    if not isinstance(identity, dict) or not identity:
        raise ValueError("character identity attributes required")
    normalized = _normalize(identity)
    if not normalized:
        raise ValueError("character identity attributes required")
    return normalized


def character_identity_sha256(identity):
    canonical = json.dumps(canonical_identity(identity), sort_keys=True,
                           ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256((SEED_DOMAIN + "\0" + canonical).encode("utf-8")).hexdigest()


def derive_character_seed(identity):
    """Stable seed for a character: same identity -> same seed, always.

    Independent of dict ordering, surrounding whitespace and letter case, so
    re-authoring the same bible does not silently change the character.
    """
    digest = character_identity_sha256(identity)
    return int(digest[:16], 16) % (MAX_SEED + 1)


def identity_from_story(story):
    """Extract seed identity attributes from a story, or ``None``.

    Only explicit character identity (approved-character fields or an opt-in
    ``character_consistency_seed`` flag with a visual bible) enables seeding;
    ordinary stories keep the previous prompt-only behaviour exactly.
    """
    if not isinstance(story, dict):
        return None
    identity = {field: story[field] for field in IDENTITY_FIELDS
                if field != "visual_bible_characters"
                and isinstance(story.get(field), str) and story[field].strip()}
    bible = story.get("visual_bible")
    characters = bible.get("characters") if isinstance(bible, dict) else None
    has_characters = isinstance(characters, dict) and bool(characters)
    explicit = bool(identity.get("character_id") or identity.get("character_bible_id"))
    if not explicit and not (story.get("character_consistency_seed") is True
                             and has_characters):
        return None
    if has_characters:
        identity["visual_bible_characters"] = characters
    return identity or None


def validate_seed(seed):
    if seed is None:
        return None
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= MAX_SEED:
        raise ValueError("character seed must be an integer in [0, %d]" % MAX_SEED)
    return seed


def reference_image_mime(reference_image):
    """Validate reference bytes by signature; return MIME type or ``None``."""
    if reference_image is None:
        return None
    if not isinstance(reference_image, (bytes, bytearray)) or not reference_image:
        raise ValueError("reference image must be non-empty PNG or JPEG bytes")
    if reference_image.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if reference_image.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    raise ValueError("reference image must be PNG or JPEG bytes")


def reference_image_sha256(reference_image):
    if reference_image is None:
        return None
    reference_image_mime(reference_image)
    return hashlib.sha256(bytes(reference_image)).hexdigest()


def conditioning_record(*, seed=None, reference_sha256=None,
                        seed_applied=False, reference_applied=False):
    """Reproducibility metadata for one generation.

    Records what was requested and whether the provider actually consumed it,
    so an ignored seed/reference is visible rather than silently assumed.
    Returns ``None`` when no conditioning was requested (default behaviour).
    """
    validate_seed(seed)
    if seed is None and reference_sha256 is None:
        return None
    return {
        "character_seed": seed,
        "reference_image_sha256": reference_sha256,
        "seed_applied": bool(seed is not None and seed_applied),
        "reference_applied": bool(reference_sha256 is not None and reference_applied),
        "continuity_status": "not_verified",
    }
