"""Export an editable decision template for pending cinematic background assets.

The template records identifiers and hashes only. It never records decisions,
changes manifests, or grants render/publication authority.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def export_template(manifest_path, output_path):
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    assets = manifest.get("assets")
    if not isinstance(assets, list):
        raise ValueError("invalid_asset_manifest")
    entries = []
    seen = set()
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        if asset.get("status", "pending_review") != "pending_review":
            continue
        asset_id = asset.get("id")
        digest = asset.get("sha256")
        if not isinstance(asset_id, str) or not asset_id:
            continue
        if not isinstance(digest, str) or len(digest) != 64:
            continue
        if asset_id in seen:
            raise ValueError("duplicate_asset_id")
        seen.add(asset_id)
        entries.append({
            "asset_id": asset_id,
            "sha256": digest,
            "decision": "",
            "note": "",
        })
    result = {
        "schema": "astra.cinematic-background-human-review-template.v1",
        "instructions": "For each asset, set decision to approve, reject, or hold. Verify the image and licence before deciding. Do not alter asset_id or sha256.",
        "decisions": entries,
        "decision_count": len(entries),
        "human_decisions_supplied": False,
        "production_manifest_modified": False,
        "render_authorized": False,
        "publication_authorized": False,
    }
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2, sort_keys=True) + "\\n",
                      encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = export_template(args.manifest, args.output)
    print(json.dumps({
        "decision_count": result["decision_count"],
        "human_decisions_supplied": False,
        "render_authorized": False,
        "publication_authorized": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
