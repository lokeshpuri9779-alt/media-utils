"""Create a hash-bound, human-editable review worksheet for ASTRA artwork.

The worksheet records visual feedback only. It cannot approve assets or alter manifests.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path


FIELDS = [
    "asset_id", "sha256", "scene", "asset_path",
    "visual_quality_1_to_5", "scene_match_1_to_5",
    "composition_1_to_5", "foreground_midground_background",
    "text_safe_area", "review_decision", "reviewer", "notes",
]


def build_review_sheet(root, output_path):
    root = Path(root).resolve()
    manifest_path = root / "art" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assets = manifest.get("assets")
    if not isinstance(assets, list):
        raise ValueError("manifest assets must be a list")
    rows, seen_ids = [], set()
    for asset in assets:
        if not isinstance(asset, dict):
            raise ValueError("invalid asset entry")
        asset_id = asset.get("id")
        if not isinstance(asset_id, str) or not asset_id or asset_id in seen_ids:
            raise ValueError("missing or duplicate asset id")
        seen_ids.add(asset_id)
        if asset.get("status") != "pending_review" or asset.get("approved_for_publication") is not False:
            raise ValueError("review worksheet accepts pending-review assets only")
        rel = Path(asset.get("path", ""))
        if rel.is_absolute():
            raise ValueError("absolute asset path rejected")
        path = (root / rel).resolve()
        if root not in path.parents or not path.is_file():
            raise ValueError("asset path escapes pack or file is missing")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != asset.get("sha256"):
            raise ValueError(f"asset hash mismatch: {asset_id}")
        tags = asset.get("tags") or []
        scene = next((tag for tag in tags if tag not in {"background", "prototype"}), "")
        rows.append({
            "asset_id": asset_id,
            "sha256": digest,
            "scene": scene,
            "asset_path": str(rel.as_posix()),
            "visual_quality_1_to_5": "",
            "scene_match_1_to_5": "",
            "composition_1_to_5": "",
            "foreground_midground_background": "",
            "text_safe_area": "",
            "review_decision": "pending",
            "reviewer": "",
            "notes": "",
        })
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return {"candidate_count": len(rows), "reviewed_count": 0, "approved_for_publication": 0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build_review_sheet(args.root, args.output), sort_keys=True))


if __name__ == "__main__":
    main()
