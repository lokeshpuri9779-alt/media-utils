"""Create a reproducible, review-only audit of the archived ASTRA visual pack.

Verifies manifest paths, SHA-256 hashes, and image readability, then exports a
scene-balanced contact sheet and CSV. This tool never changes approval state.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SCENE_TAGS = {
    "observatory", "forest", "harbor", "library", "railway", "village",
    "mountain", "desert", "underwater", "space", "laboratory", "garden",
    "lighthouse", "cave", "city", "workshop", "castle", "snowfield",
    "island", "museum",
}


def inspect_pack(root: Path) -> tuple[list[dict], dict]:
    root = root.resolve()
    manifest_path = root / "art" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest.get("assets")
    if not isinstance(entries, list):
        raise ValueError("manifest assets must be a list")

    rows: list[dict] = []
    errors: list[dict] = []
    dimensions = Counter()
    scene_counts = Counter()
    seen_ids: set[str] = set()
    seen_paths: set[str] = set()

    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append({"index": index, "error": "entry_not_object"})
            continue
        asset_id = entry.get("id")
        rel = entry.get("path")
        if not isinstance(asset_id, str) or not asset_id.strip() or not isinstance(rel, str) or not rel.strip():
            errors.append({"index": index, "id": asset_id, "error": "missing_id_or_path"})
            continue
        if asset_id in seen_ids:
            errors.append({"id": asset_id, "error": "duplicate_asset_id"})
            continue
        seen_ids.add(asset_id)
        if rel in seen_paths:
            errors.append({"id": asset_id, "error": "duplicate_asset_path"})
            continue
        seen_paths.add(rel)

        path = (root / rel).resolve()
        if root not in path.parents:
            errors.append({"id": asset_id, "error": "path_outside_pack"})
            continue
        if not path.is_file():
            errors.append({"id": asset_id, "error": "missing_file"})
            continue

        raw = path.read_bytes()
        actual_hash = hashlib.sha256(raw).hexdigest()
        expected_hash = str(entry.get("sha256") or "").lower()
        hash_ok = bool(expected_hash) and actual_hash == expected_hash
        try:
            with Image.open(path) as image:
                image.verify()
            with Image.open(path) as image:
                width, height = image.size
                image_format = image.format
        except Exception as exc:
            errors.append({"id": asset_id, "error": f"image_decode:{type(exc).__name__}"})
            continue

        dimensions[f"{width}x{height}"] += 1
        raw_tags = entry.get("tags", [])
        if not isinstance(raw_tags, list):
            errors.append({"id": asset_id, "error": "tags_not_list"})
            raw_tags = []
        tags = [str(tag).lower() for tag in raw_tags]
        scene = next((tag for tag in tags if tag in SCENE_TAGS), "uncategorized")
        scene_counts[scene] += 1
        row = {
            "id": asset_id, "path": rel, "kind": entry.get("kind", ""),
            "scene": scene, "tags": "|".join(tags), "width": width, "height": height,
            "format": image_format or "", "bytes": len(raw),
            "expected_sha256": expected_hash, "actual_sha256": actual_hash,
            "hash_ok": hash_ok, "status": entry.get("status") or "pending_review",
            "approved_for_publication": False,
        }
        rows.append(row)
        if not hash_ok:
            errors.append({"id": asset_id, "error": "sha256_missing_or_mismatch"})

    report = {
        "manifest_assets": len(entries),
        "readable_assets": len(rows),
        "integrity_errors": len(errors),
        "hash_mismatches_or_missing_hashes": sum(e["error"] == "sha256_missing_or_mismatch" for e in errors),
        "missing_files": sum(e["error"] == "missing_file" for e in errors),
        "decode_errors": sum(str(e["error"]).startswith("image_decode:") for e in errors),
        "duplicate_ids": sum(e["error"] == "duplicate_asset_id" for e in errors),
        "duplicate_paths": sum(e["error"] == "duplicate_asset_path" for e in errors),
        "path_violations": sum(e["error"] == "path_outside_pack" for e in errors),
        "dimensions": dict(sorted(dimensions.items())),
        "scene_counts": dict(sorted(scene_counts.items())),
        "all_candidates_pending_human_review": True,
        "approved_for_publication": False,
        "errors": errors,
    }
    return rows, report


def export_review(pack_root: Path, rows: list[dict], report: dict, output: Path, per_scene: int = 4) -> None:
    pack_root = pack_root.resolve()
    output.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0]) if rows else [
        "id", "path", "scene", "actual_sha256", "status", "approved_for_publication"
    ]
    with (output / "shortlist.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    (output / "audit-report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True), encoding="utf-8"
    )

    selected: dict[str, list[dict]] = defaultdict(list)
    for row in sorted(rows, key=lambda item: item["id"]):
        if row["kind"] == "background" and row["scene"] in SCENE_TAGS:
            if len(selected[row["scene"]]) < per_scene:
                selected[row["scene"]].append(row)

    cards = [row for scene in sorted(selected) for row in selected[scene]]
    thumb_w, thumb_h, label_h, cols = 150, 267, 42, 5
    rows_count = max(1, (len(cards) + cols - 1) // cols)
    sheet = Image.new("RGB", (cols * thumb_w, rows_count * (thumb_h + label_h)), "#10131c")
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 11)
    except OSError:
        font = ImageFont.load_default()

    for index, row in enumerate(cards):
        image_path = (pack_root / row["path"]).resolve()
        if pack_root not in image_path.parents:
            raise ValueError(f"unsafe image path during export: {row['path']}")
        with Image.open(image_path) as opened:
            source = opened.convert("RGB")
            source.thumbnail((thumb_w - 8, thumb_h - 8))
            x = (index % cols) * thumb_w + (thumb_w - source.width) // 2
            y = (index // cols) * (thumb_h + label_h) + (thumb_h - source.height) // 2
            sheet.paste(source, (x, y))
        label_x = (index % cols) * thumb_w + 4
        label_y = (index // cols) * (thumb_h + label_h) + thumb_h
        draw.text((label_x, label_y), row["scene"], fill="#ffffff", font=font)
        draw.text((label_x, label_y + 14), row["id"][:22], fill="#c4c9d4", font=font)
        draw.text((label_x, label_y + 27), "PENDING REVIEW", fill="#f0c36b", font=font)
    sheet.save(output / "contact-sheet.jpg", quality=90)


def run(pack_root: Path, output: Path, per_scene: int = 4) -> dict:
    rows, report = inspect_pack(pack_root)
    export_review(pack_root, rows, report, output, per_scene)
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pack-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--per-scene", type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.per_scene <= 20:
        raise SystemExit("--per-scene must be between 1 and 20")
    report = run(args.pack_root, args.output, args.per_scene)
    print(json.dumps({k: v for k, v in report.items() if k != "errors"}, sort_keys=True))
    if report["integrity_errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
