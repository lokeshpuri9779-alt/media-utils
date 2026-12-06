"""Fail-closed intake validation for cinematic ASTRA Shorts backgrounds.

This validates provenance and technical suitability only. It never approves art,
changes an asset status, or authorizes rendering/publication.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image

SCENES = frozenset({"observatory", "city", "underwater", "desert"})
LICENSES = frozenset({"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "public-domain", "original"})
TRUSTED_SOURCE_HOSTS = frozenset({"commons.wikimedia.org", "upload.wikimedia.org"})
MIN_WIDTH = 720
MIN_HEIGHT = 1280
MIN_RATIO = 0.50
MAX_RATIO = 0.65
REQUIRED_STYLE = "cinematic-photoreal"


def _https_url(value: object) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    parsed = urlparse(value)
    return parsed.scheme == "https" and bool(parsed.hostname)


def _valid_source(entry: dict, license_name: str) -> bool:
    source = entry.get("source")
    if license_name == "original":
        # A URL alone cannot establish ownership of original artwork.
        return (isinstance(source, str) and source.startswith("original:")
                and len(source.split(":", 1)[1].strip()) >= 8)
    if not _https_url(source) or not _https_url(entry.get("source_page")):
        return False
    if not _https_url(entry.get("license_url")):
        return False
    host = (urlparse(source).hostname or "").lower()
    page_host = (urlparse(entry["source_page"]).hostname or "").lower()
    if host not in TRUSTED_SOURCE_HOSTS or page_host not in TRUSTED_SOURCE_HOSTS:
        return False
    license_parsed = urlparse(entry["license_url"])
    if (license_parsed.hostname or "").lower() != "creativecommons.org":
        return False
    license_url = entry["license_url"].lower().rstrip("/")
    expected = {
        "CC0-1.0": ("creativecommons.org/publicdomain/zero/1.0",),
        "CC-BY-4.0": ("creativecommons.org/licenses/by/4.0",),
        "CC-BY-SA-4.0": ("creativecommons.org/licenses/by-sa/4.0",),
        "public-domain": ("creativecommons.org/publicdomain/mark/1.0",),
    }[license_name]
    return any(token in license_url for token in expected)


def validate_candidate(root: str | Path, entry: dict) -> dict:
    """Return a technical intake receipt; candidate remains pending human review."""
    root = Path(root).resolve()
    if not isinstance(entry, dict):
        raise ValueError("invalid_entry")
    if entry.get("kind") != "background":
        raise ValueError("not_background")
    if entry.get("format") != "shorts":
        raise ValueError("wrong_format")
    scene = entry.get("scene")
    if scene not in SCENES:
        raise ValueError("unknown_scene")
    if scene not in entry.get("tags", []):
        raise ValueError("scene_tag_missing")
    if entry.get("style") != REQUIRED_STYLE:
        raise ValueError("non_cinematic_style")
    if entry.get("status", "pending_review") != "pending_review":
        raise ValueError("intake_must_remain_pending")
    license_name = entry.get("license")
    if license_name not in LICENSES:
        raise ValueError("unsupported_license")
    if not _valid_source(entry, license_name):
        raise ValueError("source_provenance_missing")
    if license_name in {"CC-BY-4.0", "CC-BY-SA-4.0"} and not all(
            isinstance(entry.get(field), str) and entry[field].strip()
            for field in ("artist", "attribution")):
        raise ValueError("attribution_missing")
    if license_name in {"public-domain", "original"} and not entry.get("artist"):
        raise ValueError("creator_missing")

    rel = entry.get("path")
    if not isinstance(rel, str) or not rel.startswith("art/shorts/backgrounds/"):
        raise ValueError("unsafe_asset_path")
    path = (root / rel).resolve()
    allowed = (root / "art" / "shorts" / "backgrounds").resolve()
    if not path.is_relative_to(allowed) or path.suffix.lower() != ".png" or not path.is_file():
        raise ValueError("asset_file_missing_or_unsafe")

    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    expected = entry.get("sha256")
    if not isinstance(expected, str) or digest != expected.lower():
        raise ValueError("sha256_mismatch")
    with Image.open(path) as image:
        image.verify()
    with Image.open(path) as image:
        if image.format != "PNG":
            raise ValueError("not_png")
        width, height = image.size
    ratio = width / height
    if width < MIN_WIDTH or height < MIN_HEIGHT:
        raise ValueError("resolution_too_low")
    if not MIN_RATIO <= ratio <= MAX_RATIO:
        raise ValueError("not_portrait_9_16")

    return {
        "schema": "astra.cinematic-background-intake.v1",
        "asset_id": str(entry.get("id") or ""),
        "scene": scene,
        "path": rel,
        "sha256": digest,
        "dimensions": [width, height],
        "aspect_ratio": round(ratio, 5),
        "license": license_name,
        "source": entry["source"],
        "source_page": entry.get("source_page"),
        "license_url": entry.get("license_url"),
        "attribution": entry.get("attribution"),
        "artist": entry.get("artist"),
        "technical_validation": "passed",
        "editorial_status": "pending_review",
        "approval_changed": False,
        "render_authorized": False,
        "publication_authorized": False,
        "human_review_required": True,
    }


def validate_manifest(root: str | Path, manifest_path: str | Path) -> dict:
    root = Path(root).resolve()
    manifest = Path(manifest_path)
    if not manifest.is_absolute():
        manifest = root / manifest
    manifest = manifest.resolve()
    if not manifest.is_relative_to(root) or not manifest.is_file():
        raise ValueError("manifest_missing_or_unsafe")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    entries = data.get("assets")
    if not isinstance(entries, list):
        raise ValueError("invalid_assets_list")
    receipts = []
    seen_ids, seen_hashes = set(), set()
    for entry in entries:
        receipt = validate_candidate(root, entry)
        if not receipt["asset_id"] or receipt["asset_id"] in seen_ids:
            raise ValueError("duplicate_or_missing_asset_id")
        if receipt["sha256"] in seen_hashes:
            raise ValueError("duplicate_asset_content")
        seen_ids.add(receipt["asset_id"])
        seen_hashes.add(receipt["sha256"])
        receipts.append(receipt)
    return {
        "schema": "astra.cinematic-background-intake-report.v1",
        "candidate_count": len(receipts),
        "scene_counts": {scene: sum(r["scene"] == scene for r in receipts)
                         for scene in sorted(SCENES)},
        "assets": receipts,
        "approval_changed": False,
        "render_authorized": False,
        "publication_authorized": False,
        "human_review_required": True,
    }


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    parser.add_argument("--manifest", default="art/cinematic-background-intake.json")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    report = validate_manifest(args.root, args.manifest)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    print(json.dumps({k: report[k] for k in (
        "candidate_count", "scene_counts", "approval_changed",
        "render_authorized", "publication_authorized")}, sort_keys=True))
