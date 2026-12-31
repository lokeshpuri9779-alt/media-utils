"""Local generated-art asset selection for ASTRA Shorts.

Only manifest-approved, locally present assets are eligible. Missing or invalid
assets are ignored so the existing renderer remains the safe fallback.
"""
from __future__ import annotations

import hashlib
import hmac
import math
import os
import json
import re
import threading
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "art" / "manifest.json"
_WORD = re.compile(r"[a-z0-9]+")


def _tokens(value: Any) -> set[str]:
    return set(_WORD.findall(str(value or "").lower()))


def generate_semantic_assets(stories, output_root=None, limit=24):
    """Generate offline story-directed backgrounds with verified manifest."""
    import hashlib
    from PIL import ImageDraw
    root = Path(output_root or ROOT).resolve()
    folder = root / "art" / "assets" / "generated"
    folder.mkdir(parents=True, exist_ok=True)
    entries = []
    for story in list(stories)[:max(0, min(int(limit), 128))]:
        if not isinstance(story, dict):
            continue
        description = " ".join(str(story.get(k) or "") for k in (
            "story_subject", "visual", "visual_intent", "visual_prompt", "headline", "speech"))
        tags = sorted(_tokens(description))
        if not tags:
            continue
        seed = hashlib.sha256(description.encode("utf-8")).digest()
        identity = hashlib.sha256(description.encode("utf-8")).hexdigest()[:20]
        im = Image.new("RGBA", (540, 960), (0, 0, 0, 0))
        draw = ImageDraw.Draw(im, "RGBA")
        sky = tuple(45 + seed[i] % 100 for i in range(3))
        draw.rectangle((0, 0, 540, 960), fill=(*sky, 255))
        for i in range(12):
            x = (seed[i] * 37 + i * 71) % 540
            y = (seed[(i + 8) % 32] * 11 + i * 97) % 790
            radius = 15 + seed[(i + 16) % 32] % 75
            draw.ellipse((x-radius, y-radius, x+radius, y+radius),
                         fill=(min(255, sky[0] + 25), min(255, sky[1] + 32),
                               min(255, sky[2] + 40), 70))
        draw.polygon([(0, 760), (180, 670), (380, 760), (540, 680),
                      (540, 960), (0, 960)], fill=(30, 65, 75, 255))
        destination = folder / (identity + ".png")
        im.save(destination, format="PNG", optimize=True)
        with Image.open(destination) as verified:
            verified.verify()
        entries.append({"id": "semantic-" + identity,
                        "path": destination.relative_to(root).as_posix(),
                        "category": "background", "tags": tags,
                        "status": "review_only", "source": "offline-semantic-generator",
                        "sha256": hashlib.sha256(destination.read_bytes()).hexdigest()})
    manifest = root / "art" / "manifest.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    # Preserve independently reviewed art and other existing licensed assets.
    # Rebuilding semantic backgrounds must never erase their approvals.
    existing = {"assets": []}
    if manifest.exists():
        existing = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(existing, dict) or not isinstance(existing.get("assets"), list):
            raise ValueError("Invalid existing asset manifest")
    preserved = [row for row in existing["assets"]
                 if not (isinstance(row, dict)
                         and row.get("source") == "offline-semantic-generator")]
    ids = {row.get("id") for row in preserved if isinstance(row, dict)}
    merged = preserved + [row for row in entries if row["id"] not in ids]
    import os
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=manifest.parent,
                                     prefix=".semantic-", suffix=".tmp", delete=False) as handle:
        temp = Path(handle.name)
        json.dump({"assets": merged}, handle, indent=2)
        handle.write("\n")
    try:
        os.replace(temp, manifest)
    finally:
        temp.unlink(missing_ok=True)
    return {"generated": len(entries), "manifest": str(manifest)}


# --- Per-frame asset caches -------------------------------------------------
# draw_asset_for_scene() runs once per rendered frame (up to ~1800 frames per
# Short). Without caching, every frame re-read the manifest, re-hashed every
# approved asset file (SHA-256 tamper check) and re-decoded/re-fitted the
# selected image. The caches below keep those checks but only re-run them
# when the manifest bytes or an asset file's stat identity changes.
# Signed-review assets bypass the manifest cache entirely so their receipt
# verification runs on every call exactly as before. Set
# ASTRA_ASSET_CACHE=0 to disable both caches (full revalidation per frame).
_ASSET_CACHE_LOCK = threading.Lock()
_LOAD_CACHE: dict[str, tuple[tuple, tuple[dict, ...]]] = {}
_FITTED_CACHE: dict[tuple, tuple] = {}
_FITTED_CACHE_MAX = 24
_SIGNED_SOURCES = {"gemini-image", "omniroute-image", "ai-generated-image",
                   "omniroute"}


def _asset_cache_enabled() -> bool:
    return os.environ.get("ASTRA_ASSET_CACHE", "1") != "0"


def _stat_identity(path: Path) -> tuple | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_ino, st.st_size, st.st_mtime_ns)


def _manifest_fingerprint(path: Path) -> tuple | None:
    """Cheap identity of manifest + referenced files, or None to bypass.

    Returns None (cache bypass) when the manifest is unreadable/malformed or
    any row would need signed-review verification, so those paths keep their
    exact original per-call behaviour.
    """
    try:
        raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, TypeError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("assets"), list):
        return None
    root = path.parent.parent.resolve()
    identities = []
    for row in data["assets"]:
        if not isinstance(row, dict):
            continue
        if (str(row.get("source") or "").lower() in _SIGNED_SOURCES
                or row.get("review_record") or row.get("review_receipt_sha256")):
            return None
        rel = row.get("path")
        if not isinstance(rel, str) or not rel.strip():
            continue
        if "sha256" in Path(rel.replace("\\", "/")).parts:
            return None
        candidate = (root / rel).resolve()
        identities.append((str(candidate), _stat_identity(candidate)))
    return (hashlib.sha256(raw).hexdigest(), tuple(sorted(identities)))


def load_assets(manifest_path: str | Path = DEFAULT_MANIFEST) -> list[dict]:
    """Load valid, approved local assets from a JSON manifest.

    Results are cached per manifest while the manifest bytes and every
    referenced file's stat identity are unchanged; any change re-runs the
    full validation (including SHA-256 tamper checks) below. Callers get
    copies so mutating a returned row cannot pollute the cache.
    """
    path = Path(manifest_path)
    if not _asset_cache_enabled():
        return _load_assets_uncached(path)
    fingerprint = _manifest_fingerprint(path)
    if fingerprint is None:
        return _load_assets_uncached(path)
    key = str(path.resolve())
    with _ASSET_CACHE_LOCK:
        cached = _LOAD_CACHE.get(key)
        if cached is not None and cached[0] == fingerprint:
            return [{**row, "_tags": set(row["_tags"])} for row in cached[1]]
    assets = _load_assets_uncached(path)
    with _ASSET_CACHE_LOCK:
        _LOAD_CACHE[key] = (fingerprint, tuple(assets))
    return [{**row, "_tags": set(row["_tags"])} for row in assets]


def _load_assets_uncached(manifest_path: str | Path = DEFAULT_MANIFEST) -> list[dict]:
    path = Path(manifest_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(data, dict) or not isinstance(data.get("assets"), list):
        return []
    root = path.parent.parent.resolve()
    assets = []
    for row in data["assets"]:
        if not isinstance(row, dict) or row.get("status") != "approved":
            continue
        # Procedural geometry has no independent narration/scene review.
        # Reject even legacy manifests that marked it approved.
        if row.get("source") == "offline-semantic-generator":
            continue
        rel = row.get("path")
        if not isinstance(rel, str) or not rel.strip():
            continue
        candidate = (root / rel).resolve()
        if root not in candidate.parents or not candidate.is_file():
            continue
        # A reviewed image must still match its approved bytes at render time.
        # Do not silently fall back to a different scene after tampering.
        digest = row.get("sha256")
        if digest is not None:
            if not isinstance(digest, str) or len(digest) != 64 or any(
                    char not in "0123456789abcdef" for char in digest):
                continue
            try:
                if hashlib.sha256(candidate.read_bytes()).hexdigest() != digest:
                    continue
            except OSError:
                continue
        # Model-generated artwork must never become production eligible merely
        # because a provider returned a PNG or a manifest claimed approval.
        # The independent review receipt is required for AI-generated sources.
        source = str(row.get("source") or "").lower()
        # OmniRoute's immutable SHA-256 warehouse and any scene-scoped artwork
        # are review-only by provenance, even if a manifest edits the source label.
        requires_signed_review = (
            source in {"gemini-image", "omniroute-image", "ai-generated-image", "omniroute"}
            or "sha256" in Path(rel.replace("\\", "/")).parts
            or bool(row.get("review_record") or row.get("review_receipt_sha256"))
        )
        if requires_signed_review:
            if row.get("review_status") != "approved" or not row.get("review_receipt_sha256"):
                continue
            if not isinstance(digest, str):
                continue
            from astra_v2.artwork_review_contract import (
                signed_document_sha256, trusted_public_key, verify_artwork_review,
            )
            review_record = row.get("review_record")
            if not isinstance(review_record, dict):
                continue
            decision = {"record": review_record,
                        "signature_ed25519": row.get("review_signature_ed25519")}
            try:
                public_key = trusted_public_key()
                record = verify_artwork_review(
                    decision, public_key_b64=public_key,
                    expected={"request_sha256": row.get("request_sha256"),
                              "asset_sha256": digest,
                              "story_content_id": row.get("story_content_id"),
                              "scene_id": row.get("scene_id")})
                if (record.get("story_content_id") != row.get("story_content_id")
                        or record.get("scene_id") != row.get("scene_id")
                        or row.get("review_receipt_sha256") != signed_document_sha256(decision)):
                    continue
            except (ValueError, TypeError, KeyError):
                continue
        # Reject corrupt or disguised files before they enter the approved set.
        try:
            with Image.open(candidate) as opened:
                if opened.format != "PNG" or opened.width < 1 or opened.height < 1:
                    continue
                opened.verify()
        except (OSError, ValueError, SyntaxError):
            continue
        category = str(row.get("category") or "").lower()
        if category not in {"character", "prop", "background", "overlay"}:
            continue
        tags = row.get("tags", [])
        if not isinstance(tags, list):
            continue
        assets.append({**row, "_resolved_path": candidate, "_tags": _tokens(" ".join(map(str, tags)) + " " + str(row.get("id", "")))})
    return assets


def select_asset(scene: dict, manifest_path: str | Path = DEFAULT_MANIFEST) -> dict | None:
    """Choose a relevant approved asset; no match means normal rendering continues."""
    assets = load_assets(manifest_path)
    explicit_id = scene.get("artwork_asset_id")
    if explicit_id:
        matches = []
        for asset in assets:
            if asset.get("id") != explicit_id:
                continue
            # Generic reviewed assets may be explicitly assigned by ID. When
            # an asset carries story/scene scope, require both bindings to
            # match exactly; never let a scoped asset leak into another scene.
            scoped = bool(asset.get("story_content_id") or asset.get("scene_id"))
            if scoped and not (
                    asset.get("story_content_id") == scene.get("story_content_id")
                    and asset.get("scene_id") == scene.get("scene_id")
                    and asset.get("story_content_id") and asset.get("scene_id")):
                continue
            matches.append(asset)
        return matches[0] if len(matches) == 1 else None
    query = _tokens(" ".join(str(scene.get(k) or "") for k in (
        "story_subject", "visual", "visual_intent", "visual_prompt",
        "headline", "label", "speech", "action",
    )))
    if not query:
        return None
    ranked = []
    for asset in assets:
        # Story-specific art is eligible only through an exact scene binding.
        if asset.get("story_content_id") or asset.get("scene_id"):
            continue
        overlap = query & asset["_tags"]
        if not overlap:
            continue
        score = len(overlap) * 10
        if asset.get("category") == "character" and scene.get("story_subject"):
            score += 8 if _tokens(scene["story_subject"]) & asset["_tags"] else 0
        ranked.append((score, str(asset.get("id") or ""), asset))
    return sorted(ranked, key=lambda item: (-item[0], item[1]))[0][2] if ranked else None


def draw_asset_for_scene(image: Image.Image, scene: dict, t: float = 0.0,
                         manifest_path: str | Path = DEFAULT_MANIFEST) -> bool:
    """Composite one validated atlas-derived asset onto a rendered frame.

    Backgrounds fill the frame. Character/prop/overlay files must contain real
    alpha transparency; this rejects checkerboard-filled atlas crops.
    """
    asset = select_asset(scene, manifest_path)
    if asset is None:
        return False
    category = str(asset.get("category") or "").lower()
    width, height = image.size
    # The fitted image depends only on the asset file identity, category and
    # canvas; cache it instead of re-decoding + LANCZOS-fitting every frame.
    # Cached images are only ever read (paste/alpha_composite sources), never
    # mutated, so sharing one across frame-worker threads is safe. A None
    # entry caches a validation rejection for that exact file identity.
    cache_key = None
    if _asset_cache_enabled():
        identity = _stat_identity(Path(asset["_resolved_path"]))
        if identity is not None:
            cache_key = (str(asset["_resolved_path"]), identity, category,
                         width, height, image.mode)
            with _ASSET_CACHE_LOCK:
                hit = _FITTED_CACHE.get(cache_key, False)
            if hit is not False:
                if hit is None:
                    return False
                fitted, x, y = hit
                return _paste_fitted(image, fitted, x, y, category, t)
    prepared = _prepare_fitted(asset, category, width, height, image.mode)
    if cache_key is not None:
        with _ASSET_CACHE_LOCK:
            if len(_FITTED_CACHE) >= _FITTED_CACHE_MAX:
                _FITTED_CACHE.clear()
            _FITTED_CACHE[cache_key] = prepared
    if prepared is None:
        return False
    fitted, x, y = prepared
    return _paste_fitted(image, fitted, x, y, category, t)


def _paste_fitted(image, fitted, x, y, category, t) -> bool:
    # A restrained bob keeps the asset alive without independent flying parts.
    bob = int(4 * math.sin(float(t) * 1.8)) if category == "character" else 0
    if category == "background":
        image.paste(fitted, (0, 0))
    elif image.mode == "RGBA":
        image.alpha_composite(fitted, (x, y + bob))
    else:
        image.paste(fitted, (x, y + bob), fitted)
    return True


def _prepare_fitted(asset, category, width, height, mode):
    """Decode + validate + fit one asset; None means reject (fallback)."""
    try:
        with Image.open(asset["_resolved_path"]) as opened:
            source = opened.convert("RGBA")
    except (OSError, ValueError):
        return None
    if category == "background":
        if source.width < 540 or source.height < 960:
            return None
        fitted = ImageOps.fit(source, (width, height),
                              method=Image.Resampling.LANCZOS)
        return fitted.convert(mode), 0, 0
    alpha = source.getchannel("A")
    alpha_min, alpha_max = alpha.getextrema()
    # Foreground assets must contain visible pixels and genuine transparency.
    # Reject empty alpha masks as well as opaque rectangles before compositing.
    if alpha_max == 0 or alpha_min == 255:
        return None
    if source.width < 256 or source.height < 256:
        return None
    if category == "character":
        max_w, max_h = int(width * 0.76), int(height * 0.55)
        center_x, center_y = width // 2, int(height * 0.48)
    elif category == "prop":
        max_w, max_h = int(width * 0.48), int(height * 0.30)
        center_x, center_y = width // 2, int(height * 0.53)
    else:
        max_w, max_h = int(width * 0.86), int(height * 0.70)
        center_x, center_y = width // 2, int(height * 0.46)
    source.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
    return source, center_x - source.width // 2, center_y - source.height // 2
