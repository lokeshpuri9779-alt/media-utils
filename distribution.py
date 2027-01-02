from __future__ import annotations

from collections import defaultdict

MIN_ATTRIBUTED_VIEWS = 25
MIN_SOURCE_VIEWS = 10

# YouTube Analytics traffic-source values are intentionally treated as opaque
# labels. Astra learns measured quality; it does not manufacture traffic.
INTERNAL_HINTS = ("RELATED_VIDEO", "YT_SEARCH", "BROWSE", "SHORTS", "PLAYLIST", "CHANNEL")


def _num(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def source_quality(row: dict) -> float | None:
    """Retention-aware quality for a measured traffic-source row.

    estimatedMinutesWatched / views is minutes watched per attributed view.
    Tiny samples are deliberately ignored.
    """
    views = _num(row.get("views"))
    if views < MIN_SOURCE_VIEWS:
        return None
    minutes = _num(row.get("estimatedMinutesWatched"))
    return round(minutes / max(views, 1.0), 4)


def distribution_state(data: dict) -> dict:
    """Build a conservative distribution-learning snapshot from measured data."""
    sources: dict[str, dict[str, float]] = defaultdict(lambda: {"views": 0.0, "minutes": 0.0})
    genres: dict[str, dict[str, float]] = defaultdict(lambda: {"views": 0.0, "minutes": 0.0})
    eligible_videos = 0

    for _, entry in data.get("videos", {}).items():
        if entry.get("learning_excluded"):
            continue
        reports = entry.get("analytics_reports") or {}
        traffic = reports.get("traffic_sources") or {}
        if traffic.get("status") != "available":
            continue
        rows = traffic.get("rows") or []
        attributed = sum(_num(row.get("views")) for row in rows)
        if attributed < MIN_ATTRIBUTED_VIEWS:
            continue
        eligible_videos += 1
        genre = str(entry.get("genre") or "unknown")
        for row in rows:
            name = str(row.get("insightTrafficSourceType") or "UNKNOWN")
            views = _num(row.get("views"))
            minutes = _num(row.get("estimatedMinutesWatched"))
            sources[name]["views"] += views
            sources[name]["minutes"] += minutes
            genres[genre]["views"] += views
            genres[genre]["minutes"] += minutes

    ranked = []
    for name, agg in sources.items():
        if agg["views"] < MIN_SOURCE_VIEWS:
            continue
        quality = agg["minutes"] / max(agg["views"], 1.0)
        # Confidence rises gradually; a tiny high-retention source cannot dominate.
        confidence = min(1.0, agg["views"] / 100.0)
        ranked.append({
            "source": name,
            "views": int(agg["views"]),
            "minutes_per_view": round(quality, 4),
            "confidence": round(confidence, 3),
            "quality_score": round(quality * (0.5 + 0.5 * confidence), 4),
            "youtube_internal": any(h in name.upper() for h in INTERNAL_HINTS),
        })
    ranked.sort(key=lambda x: (x["quality_score"], x["views"]), reverse=True)

    genre_quality = {}
    for genre, agg in genres.items():
        if agg["views"] >= MIN_ATTRIBUTED_VIEWS:
            genre_quality[genre] = {
                "views": int(agg["views"]),
                "minutes_per_view": round(agg["minutes"] / max(agg["views"], 1.0), 4),
            }

    mode = "learn" if eligible_videos else "explore"
    return {
        "mode": mode,
        "eligible_videos": eligible_videos,
        "ranked_sources": ranked[:10],
        "genre_quality": genre_quality,
        "objective": "qualified watch time and subscriber value, not raw clicks",
        "guardrails": {
            "fake_engagement": False,
            "bot_traffic": False,
            "spam_distribution": False,
            "unauthorized_external_posting": False,
        },
        "routing": {
            "short_to_long": True,
            "long_to_short": True,
            "youtube_internal_first": True,
            "external_requires_authorized_account": True,
        },
    }


def best_internal_sources(data: dict, limit: int = 3) -> list[str]:
    state = distribution_state(data)
    return [x["source"] for x in state["ranked_sources"] if x["youtube_internal"]][:limit]


def packaging_plan(data: dict, genre: str, fmt: str) -> dict:
    """Choose conservative packaging/routing hints from measured distribution."""
    state = distribution_state(data)
    top = best_internal_sources(data, limit=3)
    upper = " ".join(top).upper()
    hints = []
    if "YT_SEARCH" in upper:
        hints.append("search_clear_title")
    if "RELATED_VIDEO" in upper or "BROWSE" in upper:
        hints.append("curiosity_title")
    if "SHORTS" in upper:
        hints.append("first_second_hook")
    if not hints:
        hints = ["clear_title", "strong_hook"]
    return {
        "mode": state["mode"],
        "genre": genre,
        "format": fmt,
        "top_internal_sources": top,
        "packaging_hints": hints,
        "brand": "RAYVAN",
        "tagline": "Stories Beyond the Ordinary.",
    }


def related_video(data: dict, *, genre: str, target_format: str) -> str | None:
    """Return the newest public, non-excluded same-genre video in target format."""
    candidates = []
    for vid, entry in data.get("videos", {}).items():
        if entry.get("learning_excluded") or entry.get("visibility") != "public":
            continue
        if entry.get("genre") != genre or entry.get("format") != target_format:
            continue
        candidates.append((str(entry.get("published_at") or ""), vid))
    return max(candidates)[1] if candidates else None


def branded_description(description: str, data: dict, *, genre: str, fmt: str) -> tuple[str, dict]:
    """Add RAYVAN identity and measured internal routing to a fresh upload."""
    plan = packaging_plan(data, genre, fmt)
    target = "long" if fmt == "short" else "short"
    related = related_video(data, genre=genre, target_format=target)
    text = description.rstrip()
    if related and ("youtube.com/watch?v=" + related) not in text:
        label = "Watch the full RAYVAN story" if fmt == "short" else "Watch the related RAYVAN Short"
        text += "\n" + label + ": https://www.youtube.com/watch?v=" + related
        # Internal pathways are deliberate: every eligible Short can feed a
        # relevant long story and vice versa without external spam.
        plan["pathway"]={"from":fmt,"to":target,"video_id":related,"mode":"youtube-internal"}
    if "RAYVAN" not in text:
        text += "\n\nRAYVAN — Stories Beyond the Ordinary."
    plan["related_video_id"] = related
    plan["external_distribution"]="disabled-unless-explicitly-authorized"
    plan["engagement_manipulation"]=False
    return text, plan


_TITLE_LIMIT = 100
_SHORTS_TAG = "#Shorts"
# A hook longer than this stops being a hook and starts replacing the title.
_HOOK_LIMIT = 48
_DANGLING = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "or",
             "the", "to", "with", "-", "—", ":"}


def _fit_title(text: str, limit: int) -> str:
    """Trim to ``limit`` on a word boundary, dropping dangling connectors."""
    text = " ".join(str(text or "").split()).strip(" ,;:-")
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].strip(" ,;:-")
    words = cut.split()
    while words and words[-1].casefold() in _DANGLING:
        words.pop()
    return " ".join(words).strip(" ,;:-")


def optimize_title(title: str, plan: dict, meta: dict) -> str:
    """Apply packaging hints without clickbait or unsupported claims.

    The hook text comes from the content metadata that already passed the
    creative gates; this only decides whether it leads the title. Measured
    ``curiosity_title`` hints apply to any format. The default explore-mode
    ``strong_hook`` hint (no analytics evidence yet) applies to Shorts, so a
    reviewed hook is not silently dropped while analytics is unavailable.
    Search-clear titles are never mutated. The result always fits YouTube's
    100-character limit with ``#Shorts`` intact for Shorts.
    """
    plan = plan or {}
    meta = meta or {}
    is_short = str(meta.get("format") or plan.get("format")) == "short"
    text = " ".join(str(title or "").split()).strip()
    # Normalise any existing tag (any case, anywhere) so it is re-added once,
    # intact, at the end instead of being truncated away.
    words = [w for w in text.split() if w.casefold() != _SHORTS_TAG.casefold()]
    base = " ".join(words).strip()
    hints = set(plan.get("packaging_hints") or [])
    hook = " ".join(str(meta.get("hook") or "").split()).strip(" ?!.-")
    budget = _TITLE_LIMIT - (len(_SHORTS_TAG) + 1 if is_short else 0)
    want_hook = "curiosity_title" in hints or ("strong_hook" in hints and is_short)
    if (
        want_hook
        and "search_clear_title" not in hints
        and hook
        and len(hook) <= _HOOK_LIMIT
        and base
        and hook.casefold() not in base.casefold()
    ):
        candidate = f"{hook}: {base}"
        # Keep the descriptive title whole; a hook that only fits by
        # mangling the title is dropped, never the other way round.
        if len(candidate) <= budget:
            base = candidate
    base = _fit_title(base, budget)
    if is_short:
        return f"{base} {_SHORTS_TAG}".strip() if base else _SHORTS_TAG
    return base
