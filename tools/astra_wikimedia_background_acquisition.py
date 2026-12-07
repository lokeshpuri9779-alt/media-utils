"""Acquire Commons candidates into a temporary, pending-review Shorts intake pack.

Only supported Wikimedia originals are downloaded. Images are center-cropped without
upscaling; every generated manifest entry remains pending human review.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse
from io import BytesIO

from PIL import Image

from tools.astra_cinematic_background_intake import validate_candidate

ALLOWED_SOURCE_HOSTS = frozenset({"upload.wikimedia.org", "thumb.wikimedia.org"})
MAX_SOURCE_BYTES = 25_000_000
MAX_DOWNLOAD_WORKERS = 1
DOWNLOAD_TIMEOUT_SECONDS = 15
DOWNLOAD_ATTEMPTS = 3
MAX_RETRY_AFTER_SECONDS = 5
USER_AGENT = "ASTRA-Cinematic-Background-Intake/1.0"
# The user explicitly selected this Commons candidate for Episode Four.
# Try it before unrelated underwater search results; it remains pending review.
PRIORITY_TITLES = {
    "underwater": ("File:Moore Reef underwater ReefScape.jpg",),
}


def _retry_after_seconds(value):
    if not value:
        return None
    try:
        return max(0.0, min(MAX_RETRY_AFTER_SECONDS, float(value)))
    except (TypeError, ValueError):
        try:
            target = parsedate_to_datetime(value)
            if target.tzinfo is None:
                target = target.replace(tzinfo=timezone.utc)
            return max(0.0, min(MAX_RETRY_AFTER_SECONDS, (target - datetime.now(timezone.utc)).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            return None


def _download(url, opener=None, *, sleeper=time.sleep, max_attempts=DOWNLOAD_ATTEMPTS, timeout=DOWNLOAD_TIMEOUT_SECONDS):
    parsed = urlparse(str(url or ""))
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_SOURCE_HOSTS:
        raise ValueError("untrusted_source_url")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    fetch = opener or urllib.request.urlopen
    for attempt in range(max_attempts):
        try:
            response = fetch(request, timeout=timeout)
            break
        except urllib.error.HTTPError as exc:
            retryable = exc.code in {429, 500, 502, 503, 504}
            if not retryable or attempt + 1 >= max_attempts:
                raise
            delay = _retry_after_seconds(exc.headers.get("Retry-After"))
            sleeper(delay if delay is not None else min(30.0, 2.0 ** attempt))
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt + 1 >= max_attempts:
                raise
            sleeper(min(4.0, 2.0 ** attempt))
    else:
        raise RuntimeError("download_retry_exhausted")
    with response:
        final_url = getattr(response, "geturl", lambda: url)()
        final_parsed = urlparse(final_url)
        if final_parsed.scheme != "https" or final_parsed.hostname not in ALLOWED_SOURCE_HOSTS:
            raise ValueError("untrusted_source_redirect")
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
        if content_type not in {"image/jpeg", "image/png", "image/webp"}:
            raise ValueError("unsupported_source_mime")
        raw = response.read(MAX_SOURCE_BYTES + 1)
    if len(raw) > MAX_SOURCE_BYTES:
        raise ValueError("source_too_large")
    return raw


def _portrait_crop(image):
    image = image.convert("RGB")
    width, height = image.size
    target_ratio = 9 / 16
    if width / height > target_ratio:
        crop_width = int(height * target_ratio)
        left = (width - crop_width) // 2
        image = image.crop((left, 0, left + crop_width, height))
    else:
        crop_height = int(width / target_ratio)
        top = (height - crop_height) // 2
        image = image.crop((0, top, width, top + crop_height))
    if image.width < 720 or image.height < 1280:
        raise ValueError("portrait_crop_resolution_too_low")
    return image


def _acquire_scene(scene, candidates, root, *, limit_per_scene, opener, sleeper):
    """Process one scene serially; Commons requests are globally serialized."""
    assets = []
    failures = []
    count = 0
    seen_creators = set()
    priority = {title: index for index, title in enumerate(PRIORITY_TITLES.get(scene, ()))}
    ordered_candidates = sorted(
        candidates,
        key=lambda item: (priority.get(item.get("title"), len(priority)),),
    )
    for candidate in ordered_candidates:
        if count >= limit_per_scene:
            break
        try:
            license_name = candidate.get("license")
            if license_name not in {"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "public-domain"}:
                raise ValueError("unsupported_license")
            if license_name in {"CC-BY-4.0", "CC-BY-SA-4.0"} and not candidate.get("artist"):
                raise ValueError("attribution_missing")
            creator_key = str(candidate.get("artist") or "").strip().casefold()
            if creator_key and creator_key in seen_creators:
                failures.append({
                    "scene": scene, "title": candidate.get("title", ""),
                    "reason": "creator_already_represented_in_scene",
                })
                continue
            raw = _download(candidate.get("preview_url") or candidate.get("source"),
                            opener=opener, sleeper=sleeper)
            with Image.open(BytesIO(raw)) as opened:
                opened.verify()
            try:
                with Image.open(BytesIO(raw)) as opened:
                    cropped = _portrait_crop(opened)
            except ValueError as exc:
                if str(exc) != "portrait_crop_resolution_too_low":
                    raise
                original_raw = _download(candidate.get("source"), opener=opener, sleeper=sleeper)
                with Image.open(BytesIO(original_raw)) as opened:
                    opened.verify()
                with Image.open(BytesIO(original_raw)) as opened:
                    cropped = _portrait_crop(opened)
            buffer = BytesIO()
            cropped.save(buffer, format="PNG", optimize=True)
            png = buffer.getvalue()
            digest = hashlib.sha256(png).hexdigest()
            filename = f"{scene}-{digest[:12]}.png"
            relative_path = f"art/shorts/backgrounds/{filename}"
            destination = root / relative_path
            destination.write_bytes(png)
            entry = {
                "id": f"{scene}-{digest[:12]}", "kind": "background",
                "format": "shorts", "scene": scene, "tags": [scene],
                "style": "cinematic-photoreal", "status": "pending_review",
                "license": license_name, "source": candidate["source"],
                "source_page": candidate["source_page"],
                "license_url": candidate["license_url"],
                "artist": candidate.get("artist", ""),
                "attribution": candidate.get("attribution", ""),
                "path": relative_path, "sha256": digest,
                "source_title": candidate.get("title", ""),
            }
            validate_candidate(root, entry)
            assets.append({
                "entry": entry,
                "report": {
                    "id": entry["id"], "scene": scene, "path": relative_path,
                    "dimensions": list(cropped.size), "license": license_name,
                    "source_page": candidate["source_page"],
                    "attribution": entry["attribution"],
                    "editorial_status": "pending_review",
                },
            })
            count += 1
            if creator_key:
                seen_creators.add(creator_key)
        except Exception as exc:
            failures.append({
                "scene": scene, "title": candidate.get("title", ""),
                "reason": str(exc)[:160],
            })
    return {"scene": scene, "count": count, "assets": assets, "failures": failures}


def acquire_candidates(discovery_path, output_root, *, limit_per_scene=4, opener=None, sleeper=time.sleep):
    discovery = json.loads(Path(discovery_path).read_text(encoding="utf-8"))
    if discovery.get("schema") != "astra.wikimedia-background-discovery.v1":
        raise ValueError("invalid_discovery_report")
    root = Path(output_root).resolve()
    (root / "art/shorts/backgrounds").mkdir(parents=True, exist_ok=True)
    manifest = {"schema": "astra.cinematic-background-intake.v1", "assets": []}
    report = {
        "schema": "astra.wikimedia-background-acquisition.v1",
        "acquired_count": 0, "failed_count": 0, "scene_counts": {},
        "assets": [], "failures": [], "approval_changed": False,
        "render_authorized": False, "publication_authorized": False,
        "human_review_required": True, "editorial_status": "pending_review",
        "download_workers": min(MAX_DOWNLOAD_WORKERS, len(discovery.get("scenes", {}))),
    }
    scenes = list(discovery.get("scenes", {}).items())
    if scenes:
        # Wikimedia Commons returned sustained HTTP 429 responses with two
        # concurrent scene workers. Serialize source requests to reduce load;
        # executor.map still preserves deterministic scene ordering.
        with ThreadPoolExecutor(max_workers=min(MAX_DOWNLOAD_WORKERS, len(scenes))) as pool:
            results = list(pool.map(
                lambda item: _acquire_scene(
                    item[0], item[1], root, limit_per_scene=limit_per_scene,
                    opener=opener, sleeper=sleeper,
                ),
                scenes,
            ))
        for result in results:  # executor.map preserves discovery scene order
            report["scene_counts"][result["scene"]] = result["count"]
            report["failures"].extend(result["failures"])
            for item in result["assets"]:
                manifest["assets"].append(item["entry"])
                report["assets"].append(item["report"])
    manifest_path = root / "art/cinematic-background-intake.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["acquired_count"] = len(manifest["assets"])
    report["failed_count"] = len(report["failures"])
    report_path = root / "acquisition-report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--discovery", required=True)
    parser.add_argument("--output-root", required=True)
    parser.add_argument("--limit-per-scene", type=int, default=4)
    args = parser.parse_args()
    report = acquire_candidates(args.discovery, args.output_root,
                                limit_per_scene=args.limit_per_scene)
    print(json.dumps({k: report[k] for k in (
        "acquired_count", "failed_count", "scene_counts",
        "approval_changed", "publication_authorized")}, sort_keys=True))


if __name__ == "__main__":
    main()
