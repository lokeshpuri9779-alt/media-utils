"""Heuristic visual QA report for ASTRA artwork; never grants publication approval.

Metrics are diagnostics for human review, not semantic or aesthetic truth.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat


def _region_metrics(image: Image.Image, box: tuple[int, int, int, int]) -> dict:
    region = image.crop(box).convert("RGB")
    gray = region.convert("L")
    edges = gray.filter(ImageFilter.FIND_EDGES)
    edge_mean = ImageStat.Stat(edges).mean[0] / 255.0
    luminance_std = ImageStat.Stat(gray).stddev[0]
    return {
        "edge_density": round(edge_mean, 4),
        "luminance_stddev": round(luminance_std, 2),
    }


def audit_image(path: Path) -> dict:
    with Image.open(path) as source:
        image = source.convert("RGB")
        width, height = image.size
        if width < 360 or height < 640:
            dimension_status = "below_short_form_minimum"
        else:
            dimension_status = "ok"

        top = _region_metrics(image, (0, 0, width, max(1, int(height * 0.18))))
        lower = _region_metrics(
            image, (0, int(height * 0.72), width, height)
        )
        full_gray = image.convert("L")
        full_stats = ImageStat.Stat(full_gray)
        channels = ImageStat.Stat(image)
        return {
            "file": path.name,
            "width": width,
            "height": height,
            "aspect_ratio": round(width / height, 4),
            "dimension_status": dimension_status,
            "mean_luminance": round(full_stats.mean[0], 2),
            "luminance_stddev": round(full_stats.stddev[0], 2),
            "channel_stddev": [round(value, 2) for value in channels.stddev],
            "caption_zones": {
                "top_18_percent": top,
                "lower_28_percent": lower,
            },
            "diagnostics": [
                "Heuristic metrics cannot determine scene meaning or visual quality.",
                "Check subtitle contrast, subject placement and text overlap manually.",
            ],
        }


def audit_directory(input_dir: Path) -> dict:
    files = sorted(
        path for path in input_dir.iterdir()
        if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    )
    return {
        "schema_version": 1,
        "purpose": "human_review_diagnostics_only",
        "approved_for_publication": False,
        "semantic_review_required": True,
        "asset_count": len(files),
        "assets": [audit_image(path) for path in files],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit_directory(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps({
        "assets_audited": report["asset_count"],
        "approved_for_publication": False,
        "report": str(args.output),
    }))


if __name__ == "__main__":
    main()
