"""Build a human-review queue for missing fiction scene backgrounds.

The original visual-pack manifest predates explicit scene/status/format fields.
This reader derives only what is unambiguously encoded by the asset path and
scene tag; absent status remains pending_review. It never approves assets.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

REQUIRED_SCENES = ("observatory", "city", "underwater", "desert")


def build_queue(manifest_path, scenes=REQUIRED_SCENES, limit=6):
    manifest_path = Path(manifest_path)
    root = manifest_path.parent.parent.resolve()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    rows = data.get("assets")
    if not isinstance(rows, list):
        raise ValueError("invalid_asset_manifest")
    if not 1 <= int(limit) <= 50:
        raise ValueError("limit_out_of_range")
    result = {
        "schema": "astra.scene-background-review-queue.v1",
        "approval_changed": False,
        "publication_authorized": False,
        "scenes": [],
    }
    for scene in scenes:
        candidates = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            tags = row.get("tags")
            rel = row.get("path")
            if not isinstance(tags, list) or scene not in tags:
                continue
            if row.get("kind") != "background" or not isinstance(rel, str):
                continue
            normalized = Path(rel)
            parts = normalized.parts
            # The restored production pack uses art/shorts/backgrounds/<scene>-*.png.
            if len(parts) < 4 or parts[:3] != ("art", "shorts", "backgrounds"):
                continue
            if row.get("format", "shorts") != "shorts":
                continue
            declared_scene = row.get("scene")
            if declared_scene is not None and declared_scene != scene:
                continue
            status = row.get("status", "pending_review")
            if status != "pending_review":
                continue
            path = (root / normalized).resolve()
            if root not in path.parents or not path.is_file():
                continue
            candidates.append({
                "id": row.get("id"),
                "scene": scene,
                "path": rel,
                "status": "pending_review",
                "style": row.get("style"),
                "sha256": row.get("sha256"),
                "source_title": row.get("source_title", row.get("title", "")),
                "source": row.get("source", ""),
                "source_page": row.get("source_page", ""),
                "license": row.get("license", ""),
                "license_url": row.get("license_url", ""),
                "artist": row.get("artist", ""),
                "attribution": row.get("attribution", ""),
            })
        result["scenes"].append({
            "scene": scene,
            "candidate_count": len(candidates),
            "candidates": candidates[:limit],
            "human_review_required": True,
        })
    result["total_candidates"] = sum(x["candidate_count"] for x in result["scenes"])
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--limit", type=int, default=6)
    args = parser.parse_args()
    result = build_queue(args.manifest, limit=args.limit)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\\n",
                      encoding="utf-8")
    print(json.dumps({
        "total_candidates": result["total_candidates"],
        "scenes": [{"scene": x["scene"], "candidate_count": x["candidate_count"]}
                   for x in result["scenes"]],
        "approval_changed": False,
        "publication_authorized": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
