"""Deterministic quality-first selection across verified illustrated assets.

No provider-specific quotas or priority. Select only assets that match the
requested scene and meet licensing, resolution and style constraints.
"""
from __future__ import annotations
import json
import os
from functools import lru_cache
from pathlib import Path
from PIL import Image
from astra_v2.illustrated_asset_validation import validate_library

@lru_cache(maxsize=8)
def _verified_inventory(root):
    """Verify each immutable restored pack once per worker process."""
    report = validate_library(root)
    manifest = json.loads((root / 'art' / 'manifest.json').read_text())
    return report, manifest


def _select_assets_uncached(root, *, kind, tags=(), style=None, min_size=128, limit=5,
                  allow_attribution=False, video_format=None):
    root=Path(root).resolve()
    # Only cache an explicitly immutable, previously restored asset pack.
    if os.getenv('ASTRA_ASSET_PACK_ENABLED') == '1' and os.getenv('ASTRA_ASSET_PACK_IMMUTABLE') == '1':
        report, manifest = _verified_inventory(root)
    else:
        report = validate_library(root)
        manifest = json.loads((root / 'art' / 'manifest.json').read_text())
    if not report["verified_files"]:
        return []
    verified={a["id"]:a for a in report["assets"]}
    if video_format not in (None, "shorts", "long"):
        raise ValueError("invalid video format")
    requested={str(tag).lower() for tag in tags}
    ranked=[]
    for entry in manifest["assets"]:
        # Integrity validation alone does not imply editorial approval. Reusable
        # asset-pack artifacts are deliberately published as pending_review.
        # Only an explicitly human-approved manifest entry may enter a render plan.
        if (entry["id"] not in verified or entry["kind"] != kind
                or entry.get("status") != "approved"):
            continue
        if entry["license"] in ("CC-BY-3.0", "CC-BY-4.0") and not allow_attribution:
            continue
        if style and entry.get("style")!=style:
            continue
        art=verified[entry["id"]]
        width,height=art["dimensions"]
        # Only full-frame backgrounds must match the output orientation.
        # Foreground cutouts are placed into explicit boxes by the compositor.
        if kind == "background" and video_format == "shorts" and width >= height:
            continue
        if kind == "background" and video_format == "long" and width <= height:
            continue
        if min(width,height)<min_size:
            continue
        labels={str(t).lower() for t in entry.get("tags",[])}
        labels.update(entry["id"].replace("-"," ").split())
        overlap=len(requested & labels)
        if requested and overlap==0:
            continue
        with Image.open(root/entry["path"]) as im:
            alpha=im.getchannel("A") if "A" in im.getbands() else None
            transparency=alpha is not None and alpha.getextrema()[0]<255
        if kind in ("character","prop","pose") and not transparency:
            continue
        score=(overlap*100)+(min(width,height)//128)*3+(15 if transparency else 0)
        ranked.append((score,entry["id"],entry))
    ranked.sort(key=lambda row:(-row[0],row[1]))
    provenance_fields = ("source_page", "license_url", "attribution",
                         "source_title", "derivative_of", "source_asset_sha256",
                         "source_original_asset_id", "source_original_asset_sha256",
                         "derivation_note")
    return [{"id":entry["id"],"path":entry["path"],"score":score,
             "sha256":verified[entry["id"]]["sha256"],
             "license":entry["license"],"source":entry["source"],
             "artist":entry["artist"],
             **{field: entry[field] for field in provenance_fields if entry.get(field)}}
            for score,_,entry in ranked[:max(0,limit)]]


@lru_cache(maxsize=64)
def _immutable_selection_cache(root, kind, tags, style, min_size, limit,
                               allow_attribution, video_format):
    """Reuse verified background/foreground rankings across shots in one job.

    The caller must have verified the restored pack and promised not to mutate it.
    Only small candidate metadata is cached; no approval or source is synthesized.
    """
    return tuple(_select_assets_uncached(
        root, kind=kind, tags=tags, style=style, min_size=min_size,
        limit=limit, allow_attribution=allow_attribution,
        video_format=video_format,
    ))


def select_assets(root, *, kind, tags=(), style=None, min_size=128, limit=5,
                  allow_attribution=False, video_format=None):
    """Select verified art; skip repeat PNG metadata opens only for pinned packs."""
    root = Path(root).resolve()
    if (os.getenv("ASTRA_ASSET_PACK_ENABLED") == "1"
            and os.getenv("ASTRA_ASSET_PACK_IMMUTABLE") == "1"):
        rows = _immutable_selection_cache(
            root, kind, tuple(tags), style, min_size, limit,
            allow_attribution, video_format,
        )
        # Never expose mutable objects stored inside the cache to a caller.
        return [dict(row) for row in rows]
    # Mutable packs MUST still validate the manifest and image bytes each time.
    return _select_assets_uncached(
        root, kind=kind, tags=tags, style=style, min_size=min_size,
        limit=limit, allow_attribution=allow_attribution,
        video_format=video_format,
    )


def select_or_request_generation(root, *, kind, tags=(), video_format=None,
                                 style=None, min_size=128, allow_attribution=False):
    """Use verified existing artwork first; report a generation gap only if none fits.

    This is a pure planning step: never calls an external provider or approves art.
    The caller may generate only when needs_generation is true.
    """
    matches = select_assets(root, kind=kind, tags=tags, style=style,
                            min_size=min_size, limit=1,
                            allow_attribution=allow_attribution,
                            video_format=video_format)
    if matches:
        return {"source": "existing_asset", "asset": matches[0],
                "needs_generation": False}
    return {"source": "missing_asset", "asset": None,
            "needs_generation": True}
