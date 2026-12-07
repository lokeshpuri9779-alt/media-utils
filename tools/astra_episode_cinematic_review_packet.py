"""Build episode-scoped, hash-bound review packets from pending cinematic intake.

This is an editorial review aid only. It does not approve assets, alter production
manifests, authorize rendering, or authorize publication.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from tools.astra_cinematic_background_intake import validate_manifest


def build_episode_packet(intake_root, manifest_path, output_dir, *,
                         episode_id, required_scenes, limit_per_scene=12):
    root = Path(intake_root).resolve()
    manifest = Path(manifest_path)
    if not manifest.is_absolute():
        manifest = root / manifest
    manifest = manifest.resolve()
    if not manifest.is_relative_to(root) or not manifest.is_file():
        raise ValueError("manifest_missing_or_unsafe")
    if not isinstance(episode_id, str) or not episode_id.strip():
        raise ValueError("episode_id_required")
    scenes = tuple(dict.fromkeys(required_scenes))
    if not scenes or any(scene not in {"observatory", "city", "underwater", "desert"}
                         for scene in scenes):
        raise ValueError("invalid_required_scenes")
    if type(limit_per_scene) is not int or limit_per_scene < 1:
        raise ValueError("invalid_limit_per_scene")

    # Validate the entire source manifest and every image hash before creating
    # a review packet; no candidate can enter on filename or metadata alone.
    intake = validate_manifest(root, manifest)
    manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
    entries = {row["id"]: row for row in manifest_data["assets"]}
    receipts = {row["asset_id"]: row for row in intake["assets"]}
    selected = []
    for scene in scenes:
        rows = [row for row in intake["assets"] if row["scene"] == scene]
        selected.extend(rows[:limit_per_scene])

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    tile_w, tile_h, label_h, columns, gap = 260, 300, 112, 3, 16
    cards = []
    for receipt in selected:
        entry = entries[receipt["asset_id"]]
        source = (root / receipt["path"]).resolve()
        if not source.is_relative_to(root) or not source.is_file():
            raise ValueError("candidate_file_missing")
        with Image.open(source) as opened:
            preview = opened.convert("RGB")
            preview.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
            tile = Image.new("RGB", (tile_w, tile_h), (25, 29, 38))
            tile.paste(preview, ((tile_w-preview.width)//2, (tile_h-preview.height)//2))
        cards.append((receipt, entry, tile))

    rows = max(1, (len(cards) + columns - 1) // columns)
    sheet = Image.new("RGB", (gap + columns*(tile_w+gap),
                              54 + gap + rows*(tile_h+label_h+gap)), (16, 20, 29))
    draw = ImageDraw.Draw(sheet)
    draw.text((gap, 16), f"ASTRA REVIEW ONLY | {episode_id} | PENDING — NOT APPROVED",
              fill=(245, 245, 245), font=ImageFont.load_default())
    for index, (receipt, entry, tile) in enumerate(cards):
        x = gap + (index % columns)*(tile_w+gap)
        y = 54 + gap + (index // columns)*(tile_h+label_h+gap)
        sheet.paste(tile, (x, y))
        lines = [
            f"{receipt['scene']} | {receipt['asset_id']}",
            f"Creator: {receipt.get('artist') or 'not supplied'}",
            f"License: {receipt['license']}",
            f"SHA256: {receipt['sha256'][:24]}",
            "PENDING REVIEW — NOT APPROVED",
        ]
        for line_index, line in enumerate(lines):
            draw.text((x, y+tile_h+4+line_index*18), line[:42],
                      fill=(255, 205, 120) if line_index == 4 else (220, 228, 238),
                      font=ImageFont.load_default())
    sheet_path = out / "episode-background-review-contact-sheet.jpg"
    sheet.save(sheet_path, quality=90, optimize=True)

    decisions = [{
        "asset_id": receipt["asset_id"],
        "sha256": receipt["sha256"],
        "scene": receipt["scene"],
        "path": receipt["path"],
        "license": receipt["license"],
        "source": receipt.get("source"),
        "source_page": receipt.get("source_page"),
        "license_url": receipt.get("license_url"),
        "artist": receipt.get("artist"),
        "attribution": receipt.get("attribution"),
        "decision": "",
        "note": "",
    } for receipt, _, _ in cards]
    template = {
        "schema": "astra.episode-scoped-cinematic-review-template.v1",
        "episode_id": episode_id,
        "required_scenes": list(scenes),
        "instructions": "Review the actual image and open the source_page and license_url before deciding. Preserve attribution exactly as supplied. Set decision to approve, reject, or hold. Do not edit asset_id, sha256, scene, path, provenance fields, or episode_id.",
        "decisions": decisions,
        "decision_count": len(decisions),
        "human_decisions_supplied": False,
        "production_manifest_modified": False,
        "production_approval_changed": False,
        "render_authorized": False,
        "publication_authorized": False,
    }
    template_path = out / "episode-background-review-decisions.json"
    template_path.write_text(json.dumps(template, indent=2, sort_keys=True)+"\n",
                             encoding="utf-8")
    summary = {
        "schema": "astra.episode-scoped-cinematic-review-packet.v1",
        "episode_id": episode_id,
        "required_scenes": list(scenes),
        "candidate_count": len(cards),
        "candidate_counts": {scene: sum(r["scene"] == scene for r, _, _ in cards)
                             for scene in scenes},
        "contact_sheet": sheet_path.name,
        "decision_template": template_path.name,
        "all_candidates_hash_validated": True,
        "editorial_status": "pending_review",
        "approval_changed": False,
        "production_manifest_modified": False,
        "render_authorized": False,
        "publication_authorized": False,
        "manual_visual_review_required": True,
    }
    (out / "episode-background-review-summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--intake-root", required=True)
    parser.add_argument("--manifest", default="art/cinematic-background-intake.json")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--required-scenes", required=True,
                        help="Comma-separated scene tags in story order")
    parser.add_argument("--limit-per-scene", type=int, default=12)
    args = parser.parse_args()
    result = build_episode_packet(
        args.intake_root, args.manifest, args.output_dir,
        episode_id=args.episode_id,
        required_scenes=[value.strip() for value in args.required_scenes.split(",") if value.strip()],
        limit_per_scene=args.limit_per_scene,
    )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
