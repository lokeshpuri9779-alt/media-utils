"""Promote only user-approved, hash-pinned cinematic assets into an ephemeral episode pack.

The restored 3,200-asset source pack is never edited in place. This tool copies the
approved episode-scoped assets into a runtime pack and appends provenance-rich
approved entries to that pack's manifest. It does not authorize rendering or upload.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

EXPECTED_SCHEMA = "astra.episode-scoped-cinematic-approval.v1"
EPISODES = {
    "rayvan-season-01-episode-01",
    "rayvan-season-01-episode-02",
    "rayvan-season-01-episode-03",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_stylized_cinematic_derivative(pack_root: Path, source_path: Path,
                                       source_asset: dict) -> dict:
    """Convert an approved photo into a graphic-novel background derivative.

    The transformation reduces photographic texture and adds restrained ink
    contours so the backgrounds sit closer to ASTRA's illustrated characters.
    Creator, source and share-alike/attribution terms remain attached.
    """
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps

    with Image.open(source_path) as original:
        image = original.convert("RGB")
        width, height = image.size
        small = image.resize((max(180, width // 2), max(180, height // 2)),
                             Image.Resampling.LANCZOS)
        small = small.filter(ImageFilter.MedianFilter(size=3))
        quantized = small.quantize(colors=28, method=Image.Quantize.MEDIANCUT).convert("RGB")
        base = quantized.resize((width, height), Image.Resampling.LANCZOS)
        edges = ImageOps.autocontrast(
            base.convert("L").filter(ImageFilter.FIND_EDGES)
        )
        edges = edges.point(lambda value: 0 if value < 48 else min(180, int(value * 0.9)))
        ink = Image.new("RGB", (width, height), (18, 24, 36))
        illustrated = Image.composite(ink, base, edges)
        illustrated = ImageEnhance.Color(illustrated).enhance(1.18)
        illustrated = ImageEnhance.Contrast(illustrated).enhance(1.10)
        relative = Path(
            f"art/shorts/backgrounds/illustrated-{source_asset['id']}.png"
        )
        target = pack_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        illustrated.save(target, format="PNG", optimize=True)

    digest = sha256(target)
    return {
        "id": f"illustrated-{source_asset['id']}-{digest[:12]}",
        "kind": "background", "format": "shorts",
        "scene": source_asset["scene"], "tags": source_asset.get("tags", [source_asset["scene"]]),
        "style": "graphic-novel-illustration", "path": str(relative),
        "sha256": digest, "status": "approved",
        "license": source_asset["license"], "source": source_asset.get("source"),
        "source_page": source_asset["source_page"],
        "license_url": source_asset["license_url"],
        "artist": source_asset["artist"], "attribution": source_asset["attribution"],
        "derivative_of": source_asset["id"],
        "source_asset_sha256": source_asset["sha256"],
        "derivation_note": (
            "Color-quantized, texture-reduced and edge-enhanced graphic-novel "
            "derivative of the user-approved source image; original creator and "
            "license attribution retained."
        ),
    }


def create_approved_observatory_crop_variant(pack_root: Path, source_asset: dict, variant_key: str) -> dict:
    """Create a documented crop derivative from an already approved CC BY-SA source.

    The derivative changes framing only; it retains the source creator, source
    page and share-alike license. It is not a newly sourced photograph.
    """
    from PIL import Image, ImageEnhance

    source_path = pack_root / source_asset["path"]
    with Image.open(source_path) as original:
        image = original.convert("RGB")
        width, height = image.size
        crop_width = max(1, int(width * 0.92))
        crop_height = max(1, int(height * 0.92))
        horizontal_focus = 0.28 if variant_key.endswith("a") else 0.72
        vertical_focus = 0.32 if variant_key.startswith("episode-one") else 0.68
        left = max(0, min(width - crop_width, int((width - crop_width) * horizontal_focus)))
        top = max(0, min(height - crop_height, int((height - crop_height) * vertical_focus)))
        image = image.crop((left, top, left + crop_width, top + crop_height))
        image = image.resize((width, height), Image.Resampling.LANCZOS)
        image = ImageEnhance.Contrast(image).enhance(1.06)
        image = ImageEnhance.Color(image).enhance(0.96)
        relative = Path(
            f"art/shorts/backgrounds/observatory-approved-crop-{variant_key}.png"
        )
        target = pack_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        image.save(target, format="PNG", optimize=True)

    digest = sha256(target)
    return {
        "id": f"observatory-approved-crop-{variant_key}-" + digest[:12],
        "kind": "background", "format": "shorts", "scene": "observatory",
        "tags": ["observatory", "telescope", "background"],
        "style": source_asset.get("style", "cinematic-photoreal"),
        "path": str(relative), "sha256": digest, "status": "approved",
        "license": source_asset["license"], "source": source_asset.get("source"),
        "source_page": source_asset["source_page"],
        "license_url": source_asset["license_url"],
        "artist": source_asset["artist"], "attribution": source_asset["attribution"],
        "derivative_of": source_asset["id"],
        "source_asset_sha256": source_asset["sha256"],
        "source_original_asset_id": source_asset.get("derivative_of"),
        "source_original_asset_sha256": source_asset.get("source_asset_sha256"),
        "derivation_note": (
            f"Framing crop and restrained tonal adjustment ({variant_key}) of an "
            "illustrated derivative of the user-approved source image; original "
            "creator and license attribution retained."
        ),
    }


def promote_episode_assets(intake_root: Path, pack_root: Path,
                           approval_path: Path, episode_id: str) -> dict:
    if episode_id not in EPISODES:
        raise ValueError("episode_not_in_approved_scope")
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    if approval.get("schema") != EXPECTED_SCHEMA:
        raise ValueError("invalid_episode_approval_scope")
    if approval.get("safeguards", {}).get("hash_bound") is not True:
        raise ValueError("approval_scope_not_hash_bound")
    if approval.get("safeguards", {}).get("license_provenance_preserved") is not True:
        raise ValueError("approval_scope_missing_provenance")
    episode_rows = [row for row in approval.get("episodes", [])
                    if row.get("episode_id") == episode_id]
    if len(episode_rows) != 1:
        raise ValueError("episode_approval_scope_missing_or_duplicate")
    approved_ids = episode_rows[0].get("assets")
    if not isinstance(approved_ids, list) or not approved_ids or len(set(approved_ids)) != len(approved_ids):
        raise ValueError("invalid_episode_asset_scope")

    intake_manifest = intake_root / "wikimedia-intake/art/cinematic-background-intake.json"
    if not intake_manifest.is_file():
        raise ValueError("pinned_intake_manifest_missing")
    manifest_data = json.loads(intake_manifest.read_text(encoding="utf-8"))
    if manifest_data.get("schema") != "astra.cinematic-background-intake.v1":
        raise ValueError("unexpected_pinned_intake_schema")
    intake_assets = manifest_data.get("assets")
    if not isinstance(intake_assets, list):
        raise ValueError("invalid_intake_assets")
    by_id = {}
    for item in intake_assets:
        if not isinstance(item, dict) or not item.get("id") or item["id"] in by_id:
            raise ValueError("duplicate_or_invalid_intake_asset")
        by_id[item["id"]] = item

    source_root = intake_root / "wikimedia-intake"
    destination_root = pack_root / "art/shorts/backgrounds"
    destination_root.mkdir(parents=True, exist_ok=True)
    production_path = pack_root / "art/manifest.json"
    production = json.loads(production_path.read_text(encoding="utf-8"))
    entries = production.get("assets")
    if not isinstance(entries, list):
        raise ValueError("production_manifest_assets_invalid")
    existing_ids = {item.get("id") for item in entries if isinstance(item, dict)}
    selected = []
    derivatives_by_source = {}
    for asset_id in approved_ids:
        asset = by_id.get(asset_id)
        if asset is None:
            raise ValueError("approved_asset_missing_from_pinned_intake")
        expected = next((item for item in approval.get("decisions", [])
                         if item.get("asset_id") == asset_id), None)
        if expected is None or expected.get("decision") != "approve":
            raise ValueError("asset_not_explicitly_approved")
        if expected.get("sha256") != asset.get("sha256"):
            raise ValueError("approval_hash_does_not_match_intake")
        for field in ("scene", "license", "source_page", "license_url",
                      "artist", "attribution", "path"):
            if not asset.get(field) or expected.get(field) != asset.get(field):
                raise ValueError("asset_provenance_mismatch")
        source = source_root / asset["path"]
        if not source.is_file() or sha256(source) != expected["sha256"]:
            raise ValueError("source_asset_hash_mismatch")
        raw_target = pack_root / asset["path"]
        raw_target.parent.mkdir(parents=True, exist_ok=True)
        if raw_target.exists() and sha256(raw_target) != expected["sha256"]:
            raise ValueError("production_asset_path_collision")
        if not raw_target.exists():
            shutil.copyfile(source, raw_target)

        # Keep the exact approved original in the isolated pack as a provenance
        # source, but do not let the compositor select it directly. The selected
        # production asset is the styled derivative below.
        if asset_id in existing_ids:
            existing = next(x for x in entries
                            if isinstance(x, dict) and x.get("id") == asset_id)
            if (existing.get("sha256") != expected["sha256"]
                    or existing.get("status") != "source_only"):
                raise ValueError("production_asset_id_collision")
        else:
            entries.append({
                "id": asset["id"], "kind": asset.get("kind", "background"),
                "format": asset.get("format", "shorts"), "scene": asset["scene"],
                "tags": asset.get("tags", []), "style": asset.get("style", "cinematic-photoreal"),
                "path": asset["path"], "sha256": expected["sha256"],
                "status": "source_only", "license": asset["license"],
                "source": asset.get("source"), "source_page": asset["source_page"],
                "license_url": asset["license_url"], "artist": asset["artist"],
                "attribution": asset["attribution"],
            })
            existing_ids.add(asset_id)

        derivative = create_stylized_cinematic_derivative(pack_root, raw_target, asset)
        if derivative["id"] in existing_ids:
            existing_derivative = next(
                x for x in entries
                if isinstance(x, dict) and x.get("id") == derivative["id"]
            )
            if (existing_derivative.get("sha256") != derivative["sha256"]
                    or existing_derivative.get("status") != "approved"):
                raise ValueError("stylized_derivative_id_collision")
        else:
            entries.append({key: derivative[key] for key in (
                "id", "kind", "format", "scene", "tags", "style", "path",
                "sha256", "status", "license", "source", "source_page",
                "license_url", "artist", "attribution", "derivative_of",
                "source_asset_sha256", "derivation_note") if key in derivative})
            existing_ids.add(derivative["id"])
        derivatives_by_source[asset_id] = derivative
        selected.append({
            "asset_id": derivative["id"], "scene": derivative["scene"],
            "sha256": derivative["sha256"], "license": derivative["license"],
            "path": derivative["path"], "source": derivative.get("source"),
            "source_page": derivative["source_page"],
            "license_url": derivative["license_url"],
            "artist": derivative["artist"], "attribution": derivative["attribution"],
            "credit_line": (
                f"{derivative['artist']} — {derivative['license']} — "
                f"{derivative['source_page']} — {derivative['license_url']}"
            ),
            "derived_from_approved_asset": asset_id,
            "source_asset_sha256": expected["sha256"],
            "derivation_note": derivative["derivation_note"],
        })

    if episode_id in (
        "rayvan-season-01-episode-01",
        "rayvan-season-01-episode-03",
    ):
        observatory_sources = [derivatives_by_source[item_id] for item_id in approved_ids
                               if by_id[item_id].get("scene") == "observatory"]
        if len(observatory_sources) < 2:
            raise ValueError("approved_observatory_sources_insufficient")
        variants = (
            [("episode-one-a", observatory_sources[0]),
             ("episode-one-b", observatory_sources[1])]
            if episode_id == "rayvan-season-01-episode-01"
            else [("episode-three-a", observatory_sources[0])]
        )
        for variant_key, base in variants:
            if base.get("license") != "CC-BY-SA-4.0":
                raise ValueError("observatory_derivative_source_license_invalid")
            variant = create_approved_observatory_crop_variant(
                pack_root, base, variant_key
            )
            if variant["id"] in existing_ids:
                existing_variant = next(
                    x for x in entries
                    if isinstance(x, dict) and x.get("id") == variant["id"]
                )
                if (existing_variant.get("sha256") != variant["sha256"]
                        or existing_variant.get("status") != "approved"):
                    raise ValueError("observatory_derivative_id_collision")
            else:
                entries.append({key: variant[key] for key in (
                    "id", "kind", "format", "scene", "tags", "style", "path",
                    "sha256", "status", "license", "source", "source_page",
                    "license_url", "artist", "attribution", "derivative_of",
                    "source_asset_sha256", "source_original_asset_id",
                    "source_original_asset_sha256", "derivation_note") if key in variant})
                existing_ids.add(variant["id"])
            selected.append({
                "asset_id": variant["id"], "scene": variant["scene"],
                "sha256": variant["sha256"], "license": variant["license"],
                "path": variant["path"], "source": variant.get("source"),
                "source_page": variant["source_page"],
                "license_url": variant["license_url"],
                "artist": variant["artist"], "attribution": variant["attribution"],
                "credit_line": (
                    f"{variant['artist']} — {variant['license']} — "
                    f"{variant['source_page']} — {variant['license_url']}"
                ),
                "derived_from_approved_asset": variant["derivative_of"],
                "source_asset_sha256": variant["source_asset_sha256"],
                "source_original_asset_id": variant["source_original_asset_id"],
                "source_original_asset_sha256": variant["source_original_asset_sha256"],
                "derivation_note": variant["derivation_note"],
            })

    production_path.write_text(json.dumps(production, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8")
    return {
        "episode_id": episode_id, "promoted_asset_count": len(selected),
        "assets": selected, "production_manifest": str(production_path),
        "render_authorized": False, "publication_authorized": False,
        "source_pack_modified": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--intake-root", required=True, type=Path)
    parser.add_argument("--pack-root", required=True, type=Path)
    parser.add_argument("--approval-scope", required=True, type=Path)
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = promote_episode_assets(args.intake_root, args.pack_root,
                                    args.approval_scope, args.episode_id)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    print(json.dumps({k: result[k] for k in
                      ("episode_id", "promoted_asset_count", "render_authorized",
                       "publication_authorized", "source_pack_modified")}, sort_keys=True))


if __name__ == "__main__":
    main()
