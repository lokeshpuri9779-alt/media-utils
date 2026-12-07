"""Validate and preserve user-approved cinematic references in an isolated episode pack.

The production renderer continues to use the original, owned ASTRA illustration pack.
Approved third-party photographs are retained as source-only references with complete
hash and license provenance; they are not selected as production backgrounds.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

EXPECTED_APPROVAL_SCHEMA = "astra.episode-scoped-cinematic-approval.v1"
EXPECTED_INTAKE_SCHEMA = "astra.cinematic-background-intake.v1"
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


def preserve_approved_references(intake_root: Path, pack_root: Path,
                                  approval_path: Path, episode_id: str) -> dict:
    if episode_id not in EPISODES:
        raise ValueError("episode_not_in_approved_scope")
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    if approval.get("schema") != EXPECTED_APPROVAL_SCHEMA:
        raise ValueError("invalid_episode_approval_scope")
    safeguards = approval.get("safeguards", {})
    if safeguards.get("hash_bound") is not True:
        raise ValueError("approval_scope_not_hash_bound")
    if safeguards.get("license_provenance_preserved") is not True:
        raise ValueError("approval_scope_missing_provenance")

    episode_rows = [row for row in approval.get("episodes", [])
                    if row.get("episode_id") == episode_id]
    if len(episode_rows) != 1:
        raise ValueError("episode_approval_scope_missing_or_duplicate")
    approved_ids = episode_rows[0].get("assets")
    if (not isinstance(approved_ids, list) or not approved_ids
            or len(set(approved_ids)) != len(approved_ids)):
        raise ValueError("invalid_episode_asset_scope")

    intake_manifest = intake_root / "wikimedia-intake/art/cinematic-background-intake.json"
    if not intake_manifest.is_file():
        raise ValueError("pinned_intake_manifest_missing")
    manifest_data = json.loads(intake_manifest.read_text(encoding="utf-8"))
    if manifest_data.get("schema") != EXPECTED_INTAKE_SCHEMA:
        raise ValueError("unexpected_pinned_intake_schema")
    intake_assets = manifest_data.get("assets")
    if not isinstance(intake_assets, list):
        raise ValueError("invalid_intake_assets")
    by_id = {}
    for item in intake_assets:
        if not isinstance(item, dict) or not item.get("id") or item["id"] in by_id:
            raise ValueError("duplicate_or_invalid_intake_asset")
        by_id[item["id"]] = item

    manifest_path = pack_root / "art/manifest.json"
    production = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = production.get("assets")
    if not isinstance(entries, list):
        raise ValueError("production_manifest_assets_invalid")
    existing_ids = {item.get("id") for item in entries if isinstance(item, dict)}

    references = []
    reference_root = pack_root / "art/approved-cinematic-references"
    reference_root.mkdir(parents=True, exist_ok=True)
    for asset_id in approved_ids:
        asset = by_id.get(asset_id)
        if asset is None:
            raise ValueError("approved_asset_missing_from_pinned_intake")
        decision = next((item for item in approval.get("decisions", [])
                         if item.get("asset_id") == asset_id), None)
        if decision is None or decision.get("decision") != "approve":
            raise ValueError("asset_not_explicitly_approved")
        if decision.get("sha256") != asset.get("sha256"):
            raise ValueError("approval_hash_does_not_match_intake")
        for field in ("scene", "license", "source_page", "license_url",
                      "artist", "attribution", "path"):
            if not asset.get(field) or decision.get(field) != asset.get(field):
                raise ValueError("asset_provenance_mismatch")

        source = intake_root / "wikimedia-intake" / asset["path"]
        if not source.is_file() or sha256(source) != decision["sha256"]:
            raise ValueError("source_asset_hash_mismatch")

        relative = Path("art/approved-cinematic-references") / f"{asset_id}.png"
        target = pack_root / relative
        if target.exists() and sha256(target) != decision["sha256"]:
            raise ValueError("approved_reference_path_collision")
        if not target.exists():
            shutil.copyfile(source, target)

        if asset_id in existing_ids:
            existing = next(item for item in entries
                            if isinstance(item, dict) and item.get("id") == asset_id)
            if (existing.get("sha256") != decision["sha256"]
                    or existing.get("status") != "source_only"):
                raise ValueError("approved_reference_id_collision")
        else:
            entries.append({
                "id": asset_id, "kind": "background", "format": "shorts",
                "scene": asset["scene"], "tags": asset.get("tags", [asset["scene"]]),
                "style": "source-reference", "path": str(relative),
                "sha256": decision["sha256"], "status": "source_only",
                "license": asset["license"], "source": asset.get("source"),
                "source_page": asset["source_page"],
                "license_url": asset["license_url"], "artist": asset["artist"],
                "attribution": asset["attribution"],
                "source_asset_path": asset["path"],
            })
            existing_ids.add(asset_id)

        credit_line = (
            f"{asset['artist']} — {asset['license']} — "
            f"{asset['source_page']} — {asset['license_url']}"
        )
        references.append({
            "asset_id": asset_id, "scene": asset["scene"],
            "sha256": decision["sha256"], "license": asset["license"],
            "path": str(relative), "source_asset_path": asset["path"],
            "source": asset.get("source"), "source_page": asset["source_page"],
            "license_url": asset["license_url"], "artist": asset["artist"],
            "attribution": asset["attribution"], "credit_line": credit_line,
            "production_selected": False,
        })

    manifest_path.write_text(
        json.dumps(production, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return {
        "episode_id": episode_id,
        "approved_reference_count": len(references),
        "production_asset_count": 0,
        "production_background_source": "original ASTRA 3,200-asset illustrated pack",
        "approved_references": references,
        "production_manifest": str(manifest_path),
        "render_authorized": False,
        "publication_authorized": False,
        "original_source_pack_modified": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--intake-root", required=True, type=Path)
    parser.add_argument("--pack-root", required=True, type=Path)
    parser.add_argument("--approval-scope", required=True, type=Path)
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = preserve_approved_references(
        args.intake_root, args.pack_root, args.approval_scope, args.episode_id
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    print(json.dumps({key: result[key] for key in (
        "episode_id", "approved_reference_count", "production_asset_count",
        "production_background_source", "render_authorized",
        "publication_authorized", "original_source_pack_modified",
    )}, sort_keys=True))


if __name__ == "__main__":
    main()
