"""Build review-only contact sheets from Wikimedia Commons thumbnail URLs."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import urlparse
import urllib.request

from PIL import Image, ImageDraw, ImageFont

ALLOWED_HOSTS = frozenset({"upload.wikimedia.org", "thumb.wikimedia.org"})
USER_AGENT = "ASTRA-Cinematic-Background-Review/1.0"
MAX_PREVIEW_BYTES = 2_000_000


def _download_preview(url, opener=None):
    parsed = urlparse(str(url or ""))
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise ValueError("untrusted_preview_url")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    response = (opener or urllib.request.urlopen)(request, timeout=20)
    with response:
        final_url = getattr(response, "geturl", lambda: url)()
        final_host = (urlparse(final_url).hostname or "").lower()
        if urlparse(final_url).scheme != "https" or final_host not in ALLOWED_HOSTS:
            raise ValueError("untrusted_preview_redirect")
        content_type = response.headers.get("Content-Type", "image/jpeg").split(";")[0]
        if not content_type.startswith("image/"):
            raise ValueError("preview_not_image")
        raw = response.read(MAX_PREVIEW_BYTES + 1)
    if len(raw) > MAX_PREVIEW_BYTES:
        raise ValueError("preview_too_large")
    return raw


def build_preview_sheets(discovery_path, output_dir, *, opener=None):
    discovery_path = Path(discovery_path)
    output_dir = Path(output_dir)
    report = json.loads(discovery_path.read_text(encoding="utf-8"))
    if report.get("schema") != "astra.wikimedia-background-discovery.v1":
        raise ValueError("invalid_discovery_report")
    output_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "schema": "astra.wikimedia-background-preview.v1",
        "preview_count": 0, "failed_count": 0, "scenes": {},
        "metadata_only_production": True, "originals_downloaded": False,
        "intake_manifest_modified": False, "approval_changed": False,
        "render_authorized": False, "publication_authorized": False,
        "human_review_required": True,
    }
    for scene, candidates in report.get("scenes", {}).items():
        cards = []
        failures = []
        for item in candidates:
            try:
                raw = _download_preview(item.get("preview_url"), opener=opener)
                from io import BytesIO
                with Image.open(BytesIO(raw)) as opened:
                    opened.verify()
                with Image.open(BytesIO(raw)) as opened:
                    thumb = opened.convert("RGB")
                    thumb.thumbnail((240, 300), Image.Resampling.LANCZOS)
                cards.append((item, thumb))
            except Exception as exc:
                failures.append({"title": item.get("title", ""), "reason": str(exc)[:120]})
        columns, tile_w, tile_h, label_h, gap = 2, 240, 300, 72, 16
        rows = max(1, (len(cards) + columns - 1) // columns)
        sheet = Image.new("RGB", (gap + columns * (tile_w + gap),
                                 44 + gap + rows * (tile_h + label_h + gap)),
                          (20, 24, 32))
        draw = ImageDraw.Draw(sheet)
        draw.text((gap, 12), f"ASTRA {scene.upper()} — CANDIDATES / NOT APPROVED",
                  fill=(245, 245, 245), font=ImageFont.load_default())
        for index, (item, thumb) in enumerate(cards):
            x = gap + (index % columns) * (tile_w + gap)
            y = 44 + gap + (index // columns) * (tile_h + label_h + gap)
            canvas = Image.new("RGB", (tile_w, tile_h), (34, 38, 48))
            canvas.paste(thumb, ((tile_w - thumb.width) // 2, (tile_h - thumb.height) // 2))
            sheet.paste(canvas, (x, y))
            title = str(item.get("title", ""))[:34]
            artist = str(item.get("artist", ""))[:32]
            license_name = str(item.get("license", ""))
            draw.text((x, y + tile_h + 3), title, fill=(235, 239, 245), font=ImageFont.load_default())
            draw.text((x, y + tile_h + 20), f"{license_name} | {artist}",
                      fill=(210, 218, 228), font=ImageFont.load_default())
            draw.text((x, y + tile_h + 39), "CANDIDATE ONLY — HUMAN REVIEW",
                      fill=(255, 205, 120), font=ImageFont.load_default())
        filename = f"{scene}-candidate-review.jpg"
        sheet.save(output_dir / filename, quality=88, optimize=True)
        summary["preview_count"] += len(cards)
        summary["failed_count"] += len(failures)
        summary["scenes"][scene] = {
            "candidate_count": len(candidates), "preview_count": len(cards),
            "failed_count": len(failures), "contact_sheet": filename,
            "failures": failures,
        }
    (output_dir / "preview-summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--discovery", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    report = build_preview_sheets(args.discovery, args.output_dir)
    print(json.dumps({k: report[k] for k in
                      ("preview_count", "failed_count", "approval_changed",
                       "publication_authorized")}, sort_keys=True))


if __name__ == "__main__":
    main()
