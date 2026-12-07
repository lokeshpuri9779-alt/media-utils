"""Render a contact sheet for pending, scene-matched ASTRA backgrounds.

This is a human-review artifact only. It never edits or approves the manifest.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from tools.astra_scene_background_review_queue import build_queue


def render_packet(manifest_path, output_dir, *, limit=6, intake_manifest=None):
    manifest_path = Path(manifest_path)
    output_dir = Path(output_dir)
    root = manifest_path.parent.parent.resolve()
    queue = build_queue(manifest_path, limit=limit)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    by_id = {row.get("id"): row for row in manifest["assets"] if isinstance(row, dict)}
    output_dir.mkdir(parents=True, exist_ok=True)

    tile_w, image_h, label_h = 240, 300, 126
    columns = 3
    gap, header_h = 18, 48
    cards = []
    for group in queue["scenes"]:
        for candidate in group["candidates"]:
            row = by_id[candidate["id"]]
            source = (root / row["path"]).resolve()
            if root not in source.parents or not source.is_file():
                continue
            with Image.open(source) as opened:
                preview = opened.convert("RGB")
                preview.thumbnail((tile_w, image_h), Image.Resampling.LANCZOS)
                canvas = Image.new("RGB", (tile_w, image_h), (28, 32, 42))
                canvas.paste(preview, ((tile_w-preview.width)//2, (image_h-preview.height)//2))
            cards.append((group["scene"], candidate, canvas))

    rows = max(1, (len(cards) + columns - 1) // columns)
    sheet = Image.new("RGB", (gap + columns*(tile_w+gap),
                              header_h + gap + rows*(image_h+label_h+gap)),
                      (17, 21, 30))
    draw = ImageDraw.Draw(sheet)
    draw.text((gap, 14), "ASTRA — PENDING SCENE BACKGROUNDS / HUMAN REVIEW ONLY",
              fill=(245, 245, 245), font=ImageFont.load_default())
    for index, (scene, candidate, thumb) in enumerate(cards):
        x = gap + (index % columns)*(tile_w+gap)
        y = header_h + gap + (index // columns)*(image_h+label_h+gap)
        sheet.paste(thumb, (x, y))
        title = str(candidate.get("source_title") or candidate.get("id") or "")[:34]
        artist = str(candidate.get("artist") or "not supplied")[:30]
        license_name = str(candidate.get("license") or "not supplied")[:32]
        attribution = str(candidate.get("attribution") or "not supplied")[:30]
        digest = str(candidate.get("sha256") or "missing")[:20]
        draw.text((x, y+image_h+4), f"{scene} | {title}",
                  fill=(235, 239, 245), font=ImageFont.load_default())
        draw.text((x, y+image_h+20), f"Creator: {artist}",
                  fill=(210, 218, 228), font=ImageFont.load_default())
        draw.text((x, y+image_h+36), f"Licence: {license_name}",
                  fill=(210, 218, 228), font=ImageFont.load_default())
        draw.text((x, y+image_h+52), f"Attribution: {attribution}",
                  fill=(210, 218, 228), font=ImageFont.load_default())
        draw.text((x, y+image_h+68), f"SHA256: {digest}",
                  fill=(210, 218, 228), font=ImageFont.load_default())
        draw.text((x, y+image_h+88), "PENDING REVIEW — NOT APPROVED",
                  fill=(255, 205, 120), font=ImageFont.load_default())

    image_path = output_dir / "scene-background-review-contact-sheet.jpg"
    sheet.save(image_path, quality=90, optimize=True)
    queue_path = output_dir / "scene-background-review-queue.json"
    queue_path.write_text(json.dumps(queue, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")

    intake_summary = None
    if intake_manifest is not None:
        # Validate the separate curated cinematic intake without mixing it into
        # the legacy production selector or granting any approval.
        from tools.astra_cinematic_background_intake import validate_manifest
        intake_report = validate_manifest(root, intake_manifest)
        intake_path = output_dir / "cinematic-background-intake-report.json"
        intake_path.write_text(json.dumps(intake_report, indent=2, sort_keys=True) + "\n",
                                encoding="utf-8")
        intake_summary = {
            "candidate_count": intake_report["candidate_count"],
            "scene_counts": intake_report["scene_counts"],
            "report": intake_path.name,
            "editorial_status": "pending_review",
            "approval_changed": False,
            "render_authorized": False,
            "publication_authorized": False,
        }

    summary = {
        "schema": "astra.scene-background-review-packet.v1",
        "candidate_count_rendered": len(cards),
        "queue_candidate_count": queue["total_candidates"],
        "scenes": [{"scene": x["scene"], "candidate_count": x["candidate_count"]}
                   for x in queue["scenes"]],
        "contact_sheet": image_path.name,
        "cinematic_intake": intake_summary,
        "approval_changed": False,
        "publication_authorized": False,
        "human_review_required": True,
    }
    (output_dir / "scene-background-review-summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--limit", type=int, default=6)
    parser.add_argument("--intake-manifest",
                        help="Optional separate curated cinematic intake manifest")
    args = parser.parse_args()
    print(json.dumps(render_packet(args.manifest, args.output_dir, limit=args.limit,
                                   intake_manifest=args.intake_manifest), sort_keys=True))


if __name__ == "__main__":
    main()
