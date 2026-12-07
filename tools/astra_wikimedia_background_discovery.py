"""Discover portrait photographic background candidates from Wikimedia Commons.

Discovery is metadata-only: it downloads no image bytes, does not create intake
manifest entries, and never approves or authorizes an asset.
"""
from __future__ import annotations

import argparse
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import time
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "ASTRA-Cinematic-Background-Research/1.0 (noncommercial review workflow)"
SCENE_QUERIES = {
    "observatory": (
        "astronomical observatory telescope dome",
        "radio telescope array landscape",
        "astronomical observatory at night",
        "telescope under observatory dome",
        "mountaintop astronomical observatory building",
    ),
    "city": (
        "city skyline skyscrapers",
        "urban aerial cityscape",
        "city architecture waterfront skyline",
    ),
    "underwater": (
        "underwater reef wide angle photography",
        "underwater seascape ocean landscape",
        "coral reef panorama underwater",
        "tropical coral reef landscape",
        "underwater coral reef blue water",
        "underwater marine landscape panorama",
        "kelp forest underwater wide angle",
        "underwater kelp forest landscape",
        "seagrass meadow underwater landscape",
        "underwater sea grass meadow",
        "underwater ocean floor landscape",
        "underwater reef ecosystem wide angle",
        "tropical fish reef underwater landscape",
        "underwater coral garden panorama",
        "underwater cave ocean landscape",
        "underwater shipwreck seascape",
        "underwater rock formations seascape",
        "ocean reef underwater photography",
        "coral reef marine life underwater",
        "underwater blue ocean seascape",
        "underwater landscape natural light",
        "reef wall underwater wide angle",
        "underwater reef slope landscape",
        "underwater marine habitat panorama",
        "vertical underwater seascape",
        "portrait underwater coral reef",
        "vertical tropical reef photography",
        "underwater landscape portrait orientation",
    ),
    "desert": (
        "sand dunes desert landscape",
        "aerial desert dunes landscape",
        "rocky desert landscape",
    ),
}
MIN_SHORT_EDGE, MIN_LONG_EDGE = 720, 1280
# Metadata relevance is deliberately a conservative pre-screen, not visual QA.
# A candidate must describe the requested environment, not merely contain a
# related object (for example, a telescope close-up is not an observatory plate).
SCENE_RELEVANCE = {
    "observatory": {
        "positive": ("observatory", "telescope dome", "radio telescope array",
                     "mountaintop telescope", "observatory building", "observatory night"),
        "hard_negative": ("diagram", "infographic", "collage", "telescope eyepiece",
                          "telescope close-up", "telescope parts", "under construction",
                          "construction site", "interior room", "ceiling of"),
    },
    "city": {
        "positive": ("city skyline", "cityscape", "skyscraper", "urban skyline",
                     "waterfront skyline", "city aerial", "downtown skyline"),
        "hard_negative": ("diagram", "infographic", "collage", "city map", "architecture plan",
                          "under construction", "construction site", "scaffolding"),
    },
    "underwater": {
        "positive": ("coral reef", "underwater landscape", "underwater seascape",
                     "kelp forest", "tropical reef", "underwater fish", "ocean floor",
                     "marine landscape", "underwater scenery", "underwater panorama",
                     "coral garden", "underwater ocean", "reef wall", "reef slope",
                     "seagrass meadow", "sea grass meadow", "underwater cave",
                     "underwater shipwreck", "underwater rock formations",
                     "marine habitat", "underwater reef", "ocean reef"),
        "hard_negative": ("diagram", "infographic", "collage", "close-up", "macro",
                          "specimen", "aquarium tank", "sea cucumber", "holothuria",
                          "nudibranch", "wire coral", "coral specimen", "coral macro",
                          "single coral", "individual coral", "national park sign",
                          "underwater sign", "no spearfishing", "sign on ocean floor",
                          "plaque", "marker"),
    },
    "desert": {
        "positive": ("sand dune", "sand dunes", "desert landscape", "desert dunes",
                     "sand sea", "sahara", "arid landscape", "badlands"),
        "hard_negative": ("diagram", "infographic", "collage", "vehicle interior",
                          "road trip", "desert highway", "road through the desert",
                          "rocky path", "desert road", "highway", "shrub",
                          "plant specimen", "botanical", "ephedra"),
    },
}


def score_scene_relevance(scene, title, description=""):
    """Return a conservative metadata-only scene relevance decision."""
    if scene not in SCENE_RELEVANCE:
        raise ValueError("unknown_scene")
    text = (str(title or "") + " " + str(description or "")).lower()
    profile = SCENE_RELEVANCE[scene]
    matched = [term for term in profile["positive"] if term in text]
    rejected = [term for term in profile["hard_negative"] if term in text]
    score = min(100, len(matched) * 35)
    if rejected:
        return {"score": 0, "matched_terms": matched,
                "rejected_terms": rejected, "eligible": False,
                "reason": "hard_negative_metadata_match"}
    eligible = bool(matched)
    return {"score": score, "matched_terms": matched,
            "rejected_terms": [], "eligible": eligible,
            "reason": "scene_terms_matched" if eligible else "no_scene_environment_match"}

MIN_RATIO, MAX_RATIO = 0.35, 2.0
PORTRAIT_RATIO_MIN, PORTRAIT_RATIO_MAX = 0.50, 0.65


class _TextOnly(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        return " ".join(" ".join(self.parts).split())


def _plain(value):
    parser = _TextOnly()
    parser.feed(unescape(str(value or "")))
    return parser.text()


def _license(metadata):
    short = _plain(metadata.get("LicenseShortName", {}).get("value", "")).lower()
    url = str(metadata.get("LicenseUrl", {}).get("value", "")).strip()
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "http" and parsed.hostname == "creativecommons.org":
        url = urllib.parse.urlunparse(parsed._replace(scheme="https"))
    if "cc0" in short and "creativecommons.org/publicdomain/zero/1.0" in url:
        return "CC0-1.0", url
    if ("cc by-sa 4.0" in short or "cc-by-sa-4.0" in short) and "creativecommons.org/licenses/by-sa/4.0" in url:
        return "CC-BY-SA-4.0", url
    if ("cc by 4.0" in short or "cc-by-4.0" in short) and "creativecommons.org/licenses/by/4.0" in url:
        return "CC-BY-4.0", url
    if "public domain mark" in short and "creativecommons.org/publicdomain/mark/1.0" in url:
        return "public-domain", url
    return None, url


def _request_json(params, opener=None, *, sleep=time.sleep, max_attempts=5):
    """Request Commons metadata with bounded backoff for transient throttling."""
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        API + "?" + query,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    fetch = opener or urllib.request.urlopen
    for attempt in range(max_attempts):
        try:
            response = fetch(request, timeout=25)
            with response:
                payload = json.loads(response.read().decode("utf-8"))
            if payload.get("error"):
                code = str(payload["error"].get("code", "unknown"))
                transient_api_errors = {
                    "ratelimited", "maxlag", "cirrussearch-too-busy-error",
                    "readonly", "internal_api_error_DBConnectionError",
                }
                if code in transient_api_errors and attempt < max_attempts - 1:
                    sleep(min(2 ** attempt, 30))
                    continue
                raise RuntimeError("commons_api_error:" + code)
            return payload
        except urllib.error.HTTPError as exc:
            if exc.code not in {429, 500, 502, 503, 504} or attempt >= max_attempts - 1:
                raise
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            try:
                delay = float(retry_after) if retry_after else min(2 ** attempt, 16)
            except (TypeError, ValueError):
                delay = min(2 ** attempt, 16)
            sleep(max(0.0, min(delay, 30.0)))
    raise RuntimeError("commons_request_retries_exhausted")


def _preview_url_for_title(title, *, opener=None):
    """Fetch a thumbnail independently so one unrenderable file cannot abort a scene."""
    try:
        payload = _request_json({
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "titles": title,
            "prop": "imageinfo",
            "iiprop": "url",
        }, opener=opener)
    except RuntimeError as exc:
        if str(exc) == "commons_api_error:urlparamnormal":
            return ""
        raise
    pages = payload.get("query", {}).get("pages", [])
    info = (pages[0].get("imageinfo") or [{}])[0] if pages else {}
    return str(info.get("thumburl", ""))


def discover_scene(scene, *, limit=20, opener=None):
    if scene not in SCENE_QUERIES:
        raise ValueError("unknown_scene")
    if not 1 <= limit <= 50:
        raise ValueError("limit_out_of_range")
    candidates = []
    seen_source_pages = set()
    seen_source_files = set()
    for query in SCENE_QUERIES[scene]:
        search_params = {
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "generator": "search",
            "gsrsearch": query,
            "gsrnamespace": 6,
            "gsrlimit": limit,
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": 1200,
        }
        try:
            payload = _request_json(search_params, opener=opener)
        except RuntimeError as exc:
            # Commons may reject thumbnail URL parameters during API normalization.
            # Retry metadata-only; discovery remains useful and never falls back to
            # downloading full-resolution originals for review previews.
            if str(exc) != "commons_api_error:urlparamnormal":
                raise
            search_params.pop("iiurlwidth", None)
            payload = _request_json(search_params, opener=opener)
        pages = payload.get("query", {}).get("pages", [])
        for page in pages:
            if len(candidates) >= limit:
                break
            info = (page.get("imageinfo") or [{}])[0]
            width, height = int(info.get("width", 0)), int(info.get("height", 0))
            ratio = width / height if height else 0
            if min(width, height) < MIN_SHORT_EDGE or max(width, height) < MIN_LONG_EDGE:
                continue
            if not MIN_RATIO <= ratio <= MAX_RATIO:
                continue
            crop_width = min(width, int(height * 9 / 16)) if width >= height else width
            crop_height = min(height, int(width * 16 / 9)) if height >= width else height
            if crop_width < MIN_SHORT_EDGE or crop_height < MIN_LONG_EDGE:
                continue
            if info.get("mime") not in {"image/jpeg", "image/png", "image/webp"}:
                continue
            meta = info.get("extmetadata") or {}
            license_name, license_url = _license(meta)
            if not license_name:
                continue
            artist = _plain(meta.get("Artist", {}).get("value", ""))
            attribution = _plain(meta.get("Attribution", {}).get("value", ""))
            description = _plain(meta.get("ImageDescription", {}).get("value", ""))
            title = page.get("title", "")
            # Keep likely background plates; reject obvious human/diver foreground subjects.
            searchable = (title + " " + description).lower()
            relevance = score_scene_relevance(scene, title, description)
            if not relevance["eligible"]:
                continue
            if scene == "underwater":
                title_searchable = title.lower()
                obvious_nonphoto = (
                    "scuba diver", "diver underwater", "underwater diver", "diving with",
                    "infographic", "diagram", "educational illustration",
                )
                ecosystem_diagram = (
                    "interdependencies" in title_searchable
                    or ("seagrass" in title_searchable and "mangrove" in title_searchable)
                )
                if any(term in searchable for term in obvious_nonphoto) or ecosystem_diagram:
                    continue
            if license_name in {"CC-BY-4.0", "CC-BY-SA-4.0"} and not artist:
                continue
            source_page = str(info.get("descriptionurl", "")).split("#", 1)[0].rstrip("/")
            source_file = str(info.get("url", "")).split("?", 1)[0]
            if not source_page or not source_file:
                continue
            if source_page in seen_source_pages or source_file in seen_source_files:
                continue
            seen_source_pages.add(source_page)
            seen_source_files.add(source_file)
            # The search response already includes thumburl via iiurlwidth=1200.
            # Avoid one extra Commons API request per candidate; no original-file
            # fallback here because review previews have a strict 2 MB limit.
            preview_url = str(info.get("thumburl", "")).strip()
            candidates.append({
                "title": title,
                "scene": scene,
                "search_query": query,
                "description": description[:500],
                "scene_relevance": relevance,
                "source": info.get("url", ""),
                "source_page": info.get("descriptionurl", ""),
                "preview_url": preview_url,
                "license": license_name,
                "license_url": license_url,
                "artist": artist,
                "attribution": attribution or artist,
                "width": width,
                "height": height,
                "aspect_ratio": round(ratio, 5),
                "requires_portrait_crop": not PORTRAIT_RATIO_MIN <= ratio <= PORTRAIT_RATIO_MAX,
                "portrait_crop_dimensions": [crop_width, crop_height],
                "mime": info.get("mime"),
                "discovery_status": "candidate_only",
                "style": "unverified_human_review_required",
                "downloaded": False,
                "approval_changed": False,
                "render_authorized": False,
                "publication_authorized": False,
            })
        if len(candidates) >= limit:
            break
    return candidates


def discover_all(*, limit=20, opener=None):
    results = {scene: discover_scene(scene, limit=limit, opener=opener)
               for scene in SCENE_QUERIES}
    return {
        "schema": "astra.wikimedia-background-discovery.v1",
        "source": "Wikimedia Commons API",
        "scene_counts": {scene: len(items) for scene, items in results.items()},
        "scenes": results,
        "metadata_only": True,
        "images_downloaded": False,
        "intake_manifest_modified": False,
        "approval_changed": False,
        "render_authorized": False,
        "publication_authorized": False,
        "human_review_required": True,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    report = discover_all(limit=args.limit)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"scene_counts": report["scene_counts"],
                      "metadata_only": True, "approval_changed": False,
                      "publication_authorized": False}, sort_keys=True))


if __name__ == "__main__":
    main()
