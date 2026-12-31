"""Local, offline ingest of exported YouTube Analytics data.

Purpose
-------
Turn a manually exported YouTube Studio / YouTube Analytics report (CSV or
JSON) into per-genre/format/hook selection scores and weights, without any
network call, credential, or API quota.  This is the offline counterpart of
the live collector in ``autonomy.refresh_analytics``: that path needs an
owner-authorized Analytics refresh token, this path needs only an export
file the owner downloaded themselves.

Why this does not import ``analytics_feedback.py``
--------------------------------------------------
The root-level ``analytics_feedback.py`` is dormant: nothing in the repo
imports it (only a coincidentally named test mentions the string), and its
normalizer defaults missing metrics to ``0`` and raises on values such as
``"1,234"``.  Rather than couple new code to it, this module mirrors its
output conventions (``ranked`` rows, ``selection_weight`` in ``1..2`` from a
0-100 score) and the live strategy shape written by ``autonomy._strategy``
(``mode`` / ``genre_scores`` / ``genre_weights`` / ``evidence`` / ``winner``),
so existing selection code that reads ``data["strategy"]`` (for example
``cloud_once.choose_content`` via ``viral_prior.rank_candidates``) can
consume the output unchanged.  ``analytics_feedback.py`` is left untouched.

Expected input columns
----------------------
One row per video (Studio: Analytics -> Advanced mode -> group by Content;
or an Analytics API ``reports.query`` JSON dump).  Header matching is
liberal: case, spaces, punctuation and common aliases are ignored, unknown
columns are ignored.  Canonical fields and accepted aliases:

===================  =====================================================
video_id  (required) video_id, videoId, content_id, Content, Video ID, id
title                title, Video title
genre                genre, category, topic, niche
format               format, creative_format, format_type, kind
hook                 hook, hook_type, opening
views     (required) views, view_count
engaged_views        engaged_views, Engaged views
watch_time_hours     Watch time (hours), watch_time_hours, watch_time
                     (bare ``watch_time`` is assumed to be hours, as in a
                     Studio export; use an explicit unit column if not)
watch_time_minutes   estimatedMinutesWatched, watch_time_minutes
avg_view_duration    averageViewDuration, Average view duration
                     (seconds, or ``h:mm:ss`` / ``m:ss`` as Studio exports)
retention_pct        averageViewPercentage, Average percentage viewed (%),
                     avg_percentage_viewed, retention, retention_pct
                     (percent 0-100+; a value <= 1.0 is read as a fraction)
subscribers_gained   subscribersGained, Subscribers gained, Subscribers
                     (as exported; Studio's column is net of losses)
likes/comments/shares, impressions, ctr (Impressions click-through rate)
duration             Duration, duration_seconds (seconds or ``h:mm:ss``)
===================  =====================================================

Fail-closed rules
-----------------
* Missing required columns (``video_id``, ``views``, and at least one of
  ``retention_pct`` / ``avg_view_duration``) raise :class:`IngestError`;
  no weights file is written.
* A row with no video id (including Studio's ``Total`` row), unparseable or
  negative views, or no usable retention signal is *skipped and counted*
  in ``source.skipped`` -- never silently treated as zero.  ``--strict``
  turns any skipped row into an error instead.
* Duplicate video ids keep the row with the most views (overlapping export
  windows) and are counted in ``source.duplicates``.
* If no row survives, ingest fails rather than emitting empty weights.

Scoring and aggregation
-----------------------
Per-video quality is retention-first, mirroring ``autonomy._strategy`` caps:
``min(100, retention_pct)`` plus bounded bonuses for likes (<=12), shares
(<=10), subscribers gained per view (<=18) and engaged-view ratio (<=8), so
raw view count alone never selects a winner.  When retention is absent it is
derived from average view duration / duration; with neither duration nor
retention, average view duration is scored against a 60-second reference and
flagged ``avd_proxy_60s`` in the ranked output.

Videos are weighted by ``log1p(views)`` so one viral video cannot dominate
its group, and each group's weighted mean is shrunk toward the global
weighted mean with prior strength ``k`` (default 10, roughly three modest
videos): ``shrunk = (sum(w*q) + k*global) / (sum(w) + k)``.

Minimum-sample guard (defaults mirror ``autonomy._strategy`` / GROWTH.md):
a video is evidence only at >= 25 views, and a group receives a selection
weight only with >= 3 evidence videos and >= 75 total views.  Groups below
the guard still appear in ``groups`` with their shrunk score and an
``ineligible_reason``, but ``genre_weights`` stays empty and ``mode`` is
``"explore"`` until at least one group qualifies.  Eligible weights keep an
exploration floor (``max(1, min_score * 0.35)``, as in ``autonomy``) and sum
to 1.  Lower the guards explicitly via CLI flags for a small channel; the
defaults are deliberately not weakened silently.

Usage
-----
``python -m astra_v2.analytics_ingest export.csv --out weights.json``
``python -m astra_v2.analytics_ingest export.json --key format``
``python -m astra_v2.analytics_ingest export.csv --exclude-file learning_policy.json``
``python -m astra_v2.analytics_ingest export.csv --performance performance.json``
(the last joins genre/format/hook by video_id, since a raw Studio export
has no genre column; export values win over joined ones)

Scores describe observed past performance only; they do not guarantee
views, subscribers, monetisation, or revenue.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

SCHEMA_VERSION = 1
DEFAULT_MIN_VIDEOS = 3
DEFAULT_MIN_VIEWS_PER_VIDEO = 25
DEFAULT_MIN_GROUP_VIEWS = 75
DEFAULT_PRIOR_STRENGTH = 10.0
# Group-key candidates in preference order when --key is not given.
DEFAULT_KEY_CANDIDATES = ("genre", "format", "hook")


class IngestError(ValueError):
    """Export is missing required data or contains no usable rows."""


def _norm_header(name: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).strip().lower())


# Normalized header -> canonical field.  See module docstring for the table.
_ALIASES = {
    "videoid": "video_id", "video": "video_id", "contentid": "video_id",
    "content": "video_id", "id": "video_id",
    "title": "title", "videotitle": "title",
    "genre": "genre", "category": "genre", "topic": "genre", "niche": "genre",
    "format": "format", "creativeformat": "format", "formattype": "format",
    "kind": "format",
    "hook": "hook", "hooktype": "hook", "opening": "hook",
    "views": "views", "viewcount": "views",
    "engagedviews": "engaged_views",
    "watchtimehours": "watch_time_hours", "watchtime": "watch_time_hours",
    "estimatedminuteswatched": "watch_time_minutes",
    "watchtimeminutes": "watch_time_minutes",
    "watchtimeseconds": "watch_time_seconds",
    "averageviewduration": "avg_view_duration_s",
    "avgviewduration": "avg_view_duration_s", "avd": "avg_view_duration_s",
    "averageviewpercentage": "retention_pct",
    "averagepercentageviewed": "retention_pct",
    "avgpercentageviewed": "retention_pct",
    "averagepercentageviewedpercent": "retention_pct",
    "retention": "retention_pct", "retentionpct": "retention_pct",
    "retentionpercent": "retention_pct",
    "subscribersgained": "subscribers_gained", "subsgained": "subscribers_gained",
    "subscribers": "subscribers_gained",
    "likes": "likes", "comments": "comments", "shares": "shares",
    "impressions": "impressions",
    "ctr": "ctr", "impressionsctr": "ctr",
    "impressionsclickthroughrate": "ctr", "clickthroughrate": "ctr",
    "duration": "duration_s", "durationseconds": "duration_s",
    "videoduration": "duration_s", "lengthseconds": "duration_s",
}

_NUMERIC_FIELDS = (
    "views", "engaged_views", "watch_time_hours", "watch_time_minutes",
    "watch_time_seconds", "subscribers_gained", "likes", "comments",
    "shares", "impressions", "ctr",
)
_DURATION_FIELDS = ("avg_view_duration_s", "duration_s")
_TEXT_FIELDS = ("video_id", "title", "genre", "format", "hook")


@dataclass
class VideoRow:
    video_id: str
    title: str = ""
    fields: dict = field(default_factory=dict)  # canonical + unknown text cols
    views: float = 0.0
    engaged_views: float | None = None
    watch_time_hours: float | None = None
    avg_view_duration_s: float | None = None
    retention_pct: float | None = None
    retention_source: str = "reported"
    subscribers_gained: float = 0.0
    likes: float = 0.0
    comments: float = 0.0
    shares: float = 0.0
    impressions: float | None = None
    ctr: float | None = None
    duration_s: float | None = None

    @property
    def weight(self) -> float:
        """Log view weight: bounded influence for a single viral video."""
        return math.log1p(max(0.0, self.views))

    @property
    def quality_score(self) -> float:
        return quality_score(self)


def quality_score(row: VideoRow) -> float:
    """Retention-first per-video score; bonus caps mirror autonomy.py."""
    views = max(1.0, row.views)
    score = min(100.0, max(0.0, row.retention_pct or 0.0))
    score += min(12.0, (row.likes / views) * 240.0)
    score += min(10.0, (row.shares / views) * 500.0)
    score += min(18.0, (row.subscribers_gained / views) * 1200.0)
    if row.engaged_views is not None:
        score += min(8.0, (row.engaged_views / views) * 10.0)
    return round(max(0.0, score), 4)


def _parse_number(value: object) -> float | None:
    """Parse '1,234', '85.3%', '1.2K', '--', '' liberally; None if absent/bad."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    text = str(value).strip().replace(",", "").replace("\u00a0", "")
    if not text or text in {"--", "-", "—"}:
        return None
    multiplier = 1.0
    if text.endswith("%"):
        text = text[:-1].strip()
    elif text[-1:].upper() in {"K", "M", "B"}:
        multiplier = {"K": 1e3, "M": 1e6, "B": 1e9}[text[-1].upper()]
        text = text[:-1].strip()
    try:
        number = float(text) * multiplier
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _parse_duration(value: object) -> float | None:
    """Seconds from a number, 'm:ss', or 'h:mm:ss' (Studio export format)."""
    if isinstance(value, str) and ":" in value:
        parts = value.strip().split(":")
        try:
            numbers = [float(p) for p in parts]
        except ValueError:
            return None
        if len(numbers) == 2:
            return numbers[0] * 60 + numbers[1]
        if len(numbers) == 3:
            return numbers[0] * 3600 + numbers[1] * 60 + numbers[2]
        return None
    return _parse_number(value)


def _canonical_row(raw: dict) -> dict:
    """Map one raw export row to canonical fields; keep unknown text columns."""
    out: dict = {}
    for header, value in raw.items():
        canonical = _ALIASES.get(_norm_header(header))
        if canonical is not None:
            # First spelling wins if an export repeats a field under aliases.
            out.setdefault(canonical, value)
        elif value is not None and str(value).strip():
            out.setdefault(_norm_header(header), str(value).strip())
    return out


def _row_from_canonical(canon: dict) -> VideoRow:
    video_id = str(canon.get("video_id") or "").strip()
    if not video_id or video_id.lower() == "total":
        raise IngestError("missing_video_id")
    views = _parse_number(canon.get("views"))
    if views is None or views < 0:
        raise IngestError("missing_or_invalid_views")
    if views == 0:
        raise IngestError("zero_views_no_evidence")

    numbers = {name: _parse_number(canon.get(name)) for name in _NUMERIC_FIELDS}
    durations = {name: _parse_duration(canon.get(name)) for name in _DURATION_FIELDS}

    retention = _parse_number(canon.get("retention_pct"))
    source = "reported"
    if retention is not None and 0 < retention <= 1.0:
        retention *= 100.0  # fraction form, e.g. 0.853
    avd = durations["avg_view_duration_s"]
    duration = durations["duration_s"]
    if retention is None and avd is not None and duration:
        retention = avd / duration * 100.0
        source = "derived_avd_duration"
    if retention is None and avd is not None:
        retention = min(100.0, avd / 60.0 * 100.0)
        source = "avd_proxy_60s"
    if retention is None or retention < 0:
        raise IngestError("missing_retention_signal")

    watch_hours = numbers["watch_time_hours"]
    if watch_hours is None and numbers["watch_time_minutes"] is not None:
        watch_hours = numbers["watch_time_minutes"] / 60.0
    if watch_hours is None and numbers["watch_time_seconds"] is not None:
        watch_hours = numbers["watch_time_seconds"] / 3600.0

    fields = {name: str(canon[name]).strip() for name in _TEXT_FIELDS
              if canon.get(name) is not None and str(canon[name]).strip()}
    for name, value in canon.items():
        if name not in _TEXT_FIELDS and isinstance(value, str) and value.strip():
            fields.setdefault(name, value.strip())

    return VideoRow(
        video_id=video_id,
        title=fields.get("title", ""),
        fields=fields,
        views=views,
        engaged_views=numbers["engaged_views"],
        watch_time_hours=watch_hours,
        avg_view_duration_s=avd,
        retention_pct=retention,
        retention_source=source,
        subscribers_gained=numbers["subscribers_gained"] or 0.0,
        likes=numbers["likes"] or 0.0,
        comments=numbers["comments"] or 0.0,
        shares=numbers["shares"] or 0.0,
        impressions=numbers["impressions"],
        ctr=numbers["ctr"],
        duration_s=duration,
    )


def parse_rows(raw_rows: Iterable[dict], *, strict: bool = False,
               exclude_ids: Iterable[str] = ()) -> tuple[list[VideoRow], dict]:
    """Validate raw export rows.  Returns (videos, source_report).

    Malformed rows are skipped and counted unless ``strict``; missing
    required columns or zero surviving rows always raise IngestError.
    """
    raw_list = [r for r in raw_rows if isinstance(r, dict)]
    if not raw_list:
        raise IngestError("export contains no data rows")
    present = set()
    for raw in raw_list:
        present.update(_ALIASES[_norm_header(h)] for h in raw
                       if _norm_header(h) in _ALIASES)
    missing = [name for name in ("video_id", "views") if name not in present]
    if not ({"retention_pct", "avg_view_duration_s"} & present):
        missing.append("retention_pct|avg_view_duration")
    if missing:
        raise IngestError(
            "export is missing required column(s): " + ", ".join(missing))

    excluded = {str(v).strip() for v in exclude_ids if str(v).strip()}
    report = {"rows_in": len(raw_list), "rows_used": 0, "skipped": [],
              "duplicates": 0, "excluded": 0}
    by_id: dict[str, VideoRow] = {}
    for index, raw in enumerate(raw_list, start=1):
        try:
            row = _row_from_canonical(_canonical_row(raw))
        except IngestError as exc:
            if strict:
                raise IngestError(f"row {index}: {exc}") from exc
            report["skipped"].append({"row": index, "reason": str(exc)})
            continue
        if row.video_id in excluded:
            report["excluded"] += 1
            continue
        previous = by_id.get(row.video_id)
        if previous is not None:
            report["duplicates"] += 1
            if (row.views, row.retention_pct or 0) <= (
                    previous.views, previous.retention_pct or 0):
                continue
        by_id[row.video_id] = row
    videos = list(by_id.values())
    report["rows_used"] = len(videos)
    if not videos:
        raise IngestError(
            "no usable video rows after validation "
            f"(skipped={len(report['skipped'])}, excluded={report['excluded']})")
    return videos, report


def load_export(path: str | Path) -> list[dict]:
    """Load a CSV or JSON export as raw row dicts.  No network, no eval."""
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    suffix = p.suffix.lower()
    if suffix == ".json" or (suffix not in {".csv", ".tsv"} and
                             text.lstrip()[:1] in "[{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise IngestError(f"invalid JSON export: {exc}") from exc
        return _rows_from_json(data)
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel_tab if suffix == ".tsv" else csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        raise IngestError("CSV export has no header row")
    return [dict(row) for row in reader if any(
        str(v).strip() for v in row.values() if v is not None)]


def _rows_from_json(data: object) -> list[dict]:
    if isinstance(data, list):
        rows = [r for r in data if isinstance(r, dict)]
        if len(rows) != len(data):
            raise IngestError("JSON export list must contain only objects")
        return rows
    if isinstance(data, dict):
        # YouTube Analytics API reports.query shape.
        headers = [h.get("name") for h in data.get("columnHeaders") or []
                   if isinstance(h, dict)]
        if headers and isinstance(data.get("rows"), list):
            return [dict(zip(headers, row)) for row in data["rows"]
                    if isinstance(row, (list, tuple))]
        for key in ("rows", "videos", "data", "items"):
            value = data.get(key)
            if isinstance(value, list):
                return _rows_from_json(value)
            if isinstance(value, dict):  # {"videos": {video_id: {...}}}
                return [{"video_id": vid, **(entry or {})}
                        for vid, entry in value.items()
                        if isinstance(entry, dict)]
    raise IngestError("unrecognized JSON export shape; expected a list of "
                      "row objects, {rows: [...]}, or an Analytics API report")


def _resolve_key(videos: Sequence[VideoRow], key: str | None) -> list[str]:
    """Resolve --key (single column or comma composite) to canonical names."""
    if key:
        parts = []
        for part in key.split(","):
            name = part.strip()
            canonical = _ALIASES.get(_norm_header(name), _norm_header(name))
            if not any(canonical in v.fields for v in videos):
                raise IngestError(
                    f"group key column {name!r} is absent or empty in export")
            parts.append(canonical)
        return parts
    for candidate in DEFAULT_KEY_CANDIDATES:
        if any(candidate in v.fields for v in videos):
            return [candidate]
    raise IngestError(
        "export has no genre/format/hook column to group by; "
        "add one or pass --key <column>")


def aggregate(videos: Sequence[VideoRow], *, key: str | None = None,
              min_videos: int = DEFAULT_MIN_VIDEOS,
              min_views_per_video: float = DEFAULT_MIN_VIEWS_PER_VIDEO,
              min_group_views: float = DEFAULT_MIN_GROUP_VIEWS,
              prior_strength: float = DEFAULT_PRIOR_STRENGTH) -> dict:
    """Aggregate validated videos into selection scores/weights (see docstring)."""
    if min_videos < 1 or min_views_per_video < 0 or min_group_views < 0 \
            or prior_strength < 0:
        raise IngestError("guard parameters must be non-negative "
                          "(min_videos >= 1)")
    key_parts = _resolve_key(videos, key)
    key_name = ",".join(key_parts)

    def group_of(video: VideoRow) -> str | None:
        # A video with no value for the group key is ungrouped evidence:
        # counted, but never allowed to form a winning "unknown" group.
        values = [video.fields.get(part, "").strip() for part in key_parts]
        return "|".join(values) if all(values) else None

    evidence = [v for v in videos if v.views >= min_views_per_video]
    below = len(videos) - len(evidence)
    if evidence:
        global_mean = (sum(v.weight * v.quality_score for v in evidence)
                       / sum(v.weight for v in evidence))
    else:
        global_mean = 0.0

    grouped: dict[str, list[VideoRow]] = {}
    ungrouped = 0
    for video in videos:
        name = group_of(video)
        if name is None:
            ungrouped += 1
        else:
            grouped.setdefault(name, []).append(video)

    groups: dict[str, dict] = {}
    for name in sorted(grouped):
        rows = grouped[name]
        ev = [v for v in rows if v.views >= min_views_per_video]
        weight_sum = sum(v.weight for v in ev)
        weighted = sum(v.weight * v.quality_score for v in ev)
        mean = weighted / weight_sum if weight_sum else 0.0
        shrunk = ((weighted + prior_strength * global_mean)
                  / (weight_sum + prior_strength)) if ev else global_mean
        views_total = sum(v.views for v in ev)
        reasons = []
        if len(ev) < min_videos:
            reasons.append(f"only {len(ev)} evidence video(s), need {min_videos}")
        if views_total < min_group_views:
            reasons.append(f"only {views_total:g} evidence views, "
                           f"need {min_group_views:g}")
        retention_weight = sum(v.weight for v in ev)
        groups[name] = {
            "videos": len(rows),
            "eligible_videos": len(ev),
            "views": round(views_total, 2),
            "subscribers_gained": round(sum(v.subscribers_gained for v in ev), 2),
            "watch_time_hours": round(sum(v.watch_time_hours or 0 for v in ev), 4),
            "weighted_retention_pct": round(
                sum(v.weight * (v.retention_pct or 0) for v in ev)
                / retention_weight, 3) if retention_weight else None,
            "mean_score": round(mean, 3),
            "shrunk_score": round(shrunk, 3),
            "eligible": not reasons,
            "ineligible_reason": "; ".join(reasons) or None,
            "weight": 0.0,
            "selection_weight": round(1.0 + min(100.0, shrunk) / 100.0, 3),
            "selection_multiplier": 1.0,
        }

    eligible = {name: g for name, g in groups.items() if g["eligible"]}
    scores = {name: g["shrunk_score"] for name, g in eligible.items()}
    weights: dict[str, float] = {}
    if scores:
        floor = max(1.0, min(scores.values()) * 0.35)  # exploration floor
        raw = {name: max(floor, score) for name, score in scores.items()}
        total = sum(raw.values())
        weights = {name: round(value / total, 4) for name, value in raw.items()}
        for name, weight in weights.items():
            groups[name]["weight"] = weight
            groups[name]["selection_multiplier"] = round(
                weight * len(weights), 4)

    ranked = sorted(videos, key=lambda v: v.quality_score, reverse=True)
    return {
        "schema_version": SCHEMA_VERSION,
        "key": key_name,
        "mode": "learn" if weights else "explore",
        "winner": max(scores, key=scores.get) if scores else None,
        # autonomy._strategy-compatible names, plus generic aliases.
        "genre_scores": scores,
        "genre_weights": weights,
        "scores": scores,
        "weights": weights,
        "evidence": {name: g["eligible_videos"] for name, g in eligible.items()},
        "global": {
            "videos": len(videos),
            "evidence_videos": len(evidence),
            "below_min_views": below,
            "ungrouped_videos": ungrouped,
            "views": round(sum(v.views for v in evidence), 2),
            "weighted_mean_score": round(global_mean, 3),
        },
        "groups": groups,
        "ranked_videos": [{
            "video_id": v.video_id,
            "content_id": v.video_id,
            "title": v.title,
            "group": group_of(v) or "unknown",
            "views": v.views,
            "retention_pct": round(v.retention_pct or 0.0, 3),
            "retention_source": v.retention_source,
            "avg_view_duration_s": v.avg_view_duration_s,
            "subscribers_gained": v.subscribers_gained,
            "quality_score": v.quality_score,
            "performance_score": round(min(100.0, v.quality_score), 2),
            "selection_weight": round(
                1.0 + min(100.0, v.quality_score) / 100.0, 3),
            "evidence": v.views >= min_views_per_video,
        } for v in ranked],
        "guardrails": {
            "min_videos_per_group": min_videos,
            "min_views_per_video": min_views_per_video,
            "min_group_views": min_group_views,
            "prior_strength": prior_strength,
            "weighting": "log1p(views) per video; group mean shrunk "
                         "toward global weighted mean",
        },
        "reason": (
            "Retention-first scores from exported analytics; groups below "
            "the minimum-sample guard receive no selection weight."
            if weights else
            "No group meets the minimum-sample guard yet; keep exploring "
            "instead of selecting from thin evidence."),
    }


def apply_performance_metadata(videos: Sequence[VideoRow],
                               performance: dict) -> int:
    """Fill missing genre/format/hook/title from a performance.json dict.

    A raw Studio export has no genre column; Astra already records genre per
    published video id in performance.json, so joining locally by video_id
    (or by the entry's content_id) makes an unedited export usable.  Export
    values always win; returns how many videos gained a group field.
    """
    entries = performance.get("videos") if isinstance(performance, dict) \
        else None
    if not isinstance(entries, dict):
        raise IngestError("performance file has no 'videos' object")
    by_id: dict[str, dict] = {}
    for vid, entry in entries.items():
        if isinstance(entry, dict):
            by_id[str(vid)] = entry
            if entry.get("content_id"):
                by_id.setdefault(str(entry["content_id"]), entry)
    filled = 0
    for video in videos:
        entry = by_id.get(video.video_id)
        if not entry:
            continue
        gained = False
        for name in ("genre", "format", "hook", "title"):
            value = entry.get(name) or (
                entry.get("creative_format") if name == "format" else None)
            if value and name not in video.fields:
                video.fields[name] = str(value).strip()
                gained = gained or name != "title"
        if not video.title and video.fields.get("title"):
            video.title = video.fields["title"]
        filled += 1 if gained else 0
    return filled


def ingest(path: str | Path, *, key: str | None = None, strict: bool = False,
           exclude_ids: Iterable[str] = (),
           performance_path: str | Path | None = None,
           **aggregate_kwargs) -> dict:
    """Load, validate, and aggregate one export file into a weights dict."""
    videos, report = parse_rows(load_export(path), strict=strict,
                                exclude_ids=exclude_ids)
    if performance_path is not None:
        try:
            performance = json.loads(
                Path(performance_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise IngestError(
                f"cannot read performance file {performance_path}: {exc}"
            ) from exc
        report["metadata_filled_from_performance"] = \
            apply_performance_metadata(videos, performance)
    result = aggregate(videos, key=key, **aggregate_kwargs)
    result["source"] = {"file": str(path), **report}
    return result


def _load_exclude_file(path: str) -> set[str]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IngestError(f"cannot read exclude file {path}: {exc}") from exc
    if isinstance(data, dict):
        ids = data.get("excluded_video_ids") or data.get("exclude") or []
    elif isinstance(data, list):
        ids = data
    else:
        ids = []
    if not isinstance(ids, list):
        raise IngestError(f"exclude file {path} has no excluded_video_ids list")
    return {str(v).strip() for v in ids if str(v).strip()}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m astra_v2.analytics_ingest",
        description="Ingest an exported YouTube Analytics CSV/JSON file "
                    "(offline; no API calls or credentials) and emit "
                    "retention-based selection weights as JSON.")
    parser.add_argument("input", help="exported .csv/.tsv/.json file")
    parser.add_argument("--out", help="write weights JSON here "
                                      "(default: stdout)")
    parser.add_argument("--key", help="group column, e.g. genre, format, "
                                      "hook, or a composite like genre,format "
                                      "(default: first of genre/format/hook present)")
    parser.add_argument("--min-videos", type=int, default=DEFAULT_MIN_VIDEOS,
                        help=f"evidence videos per group (default {DEFAULT_MIN_VIDEOS})")
    parser.add_argument("--min-views-per-video", type=float,
                        default=DEFAULT_MIN_VIEWS_PER_VIDEO,
                        help="views for a video to count as evidence "
                             f"(default {DEFAULT_MIN_VIEWS_PER_VIDEO:g})")
    parser.add_argument("--min-group-views", type=float,
                        default=DEFAULT_MIN_GROUP_VIEWS,
                        help=f"evidence views per group (default {DEFAULT_MIN_GROUP_VIEWS:g})")
    parser.add_argument("--prior-strength", type=float,
                        default=DEFAULT_PRIOR_STRENGTH,
                        help="shrinkage prior weight toward the global mean "
                             f"(default {DEFAULT_PRIOR_STRENGTH:g})")
    parser.add_argument("--exclude", action="append", default=[],
                        metavar="ID[,ID...]",
                        help="video id(s) to exclude from learning; repeatable")
    parser.add_argument("--exclude-file",
                        help="JSON file with excluded_video_ids, e.g. "
                             "learning_policy.json (owner test videos)")
    parser.add_argument("--performance",
                        help="performance.json to join genre/format/hook "
                             "by video_id when the export lacks them "
                             "(a raw Studio export has no genre column)")
    parser.add_argument("--strict", action="store_true",
                        help="fail on any malformed row instead of "
                             "skipping and counting it")
    args = parser.parse_args(argv)

    exclude_ids: set[str] = set()
    for chunk in args.exclude:
        exclude_ids.update(v.strip() for v in chunk.split(",") if v.strip())
    try:
        if args.exclude_file:
            exclude_ids.update(_load_exclude_file(args.exclude_file))
        result = ingest(
            args.input, key=args.key, strict=args.strict,
            exclude_ids=exclude_ids, performance_path=args.performance,
            min_videos=args.min_videos,
            min_views_per_video=args.min_views_per_video,
            min_group_views=args.min_group_views,
            prior_strength=args.prior_strength)
    except (IngestError, OSError) as exc:
        print(f"analytics_ingest: {exc}", file=sys.stderr)
        return 2

    payload = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(out)  # never leave a partial weights file behind
        print(f"wrote {out} mode={result['mode']} key={result['key']} "
              f"groups={len(result['groups'])} "
              f"weights={result['genre_weights']}")
    else:
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
