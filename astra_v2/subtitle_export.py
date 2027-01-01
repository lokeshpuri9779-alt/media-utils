"""SRT/WebVTT subtitle export from existing caption timing manifests.

The caption lanes already produce a manifest of rows shaped
``{"caption": str, "start": float, "end": float, ...}`` (see
``caption_only_renderer`` sidecars and ``caption_short_pipeline`` scene
manifests) but only burned the captions into the video. This module turns
that same timing data into portable subtitle sidecars. Pure functions, no
I/O except the explicit ``write_subtitle_sidecars`` helper; timing values
are passed through unchanged (they remain estimates where the source
manifest says so — export does not claim forced alignment).
"""
from __future__ import annotations

import math
from pathlib import Path

# Readability guardrail (characters per second). Above this, viewers
# generally cannot finish the card; reported as a warning, never a rewrite.
MAX_READABLE_CHARS_PER_SECOND = 21.0


def normalize_caption_rows(source) -> list[dict]:
    """Validate caption rows from a manifest list or sidecar dict.

    Fail closed: empty text, non-finite/negative times, ``end <= start``,
    or rows that go backwards/overlap raise ``ValueError`` instead of
    emitting a silently broken subtitle file.
    """
    if isinstance(source, dict):
        rows = source.get("captions")
    else:
        rows = source
    if not isinstance(rows, list) or not rows:
        raise ValueError("subtitle_rows_missing")
    normalized: list[dict] = []
    previous_end = 0.0
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"subtitle_row_invalid:{index}")
        text = " ".join(str(row.get("caption") or row.get("text") or "").split())
        try:
            start = float(row["start"])
            end = float(row["end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"subtitle_row_timing_invalid:{index}") from exc
        if not text:
            raise ValueError(f"subtitle_row_text_empty:{index}")
        if not (math.isfinite(start) and math.isfinite(end)):
            raise ValueError(f"subtitle_row_timing_not_finite:{index}")
        if start < 0 or end <= start:
            raise ValueError(f"subtitle_row_timing_invalid:{index}")
        if start < previous_end - 1e-9:
            raise ValueError(f"subtitle_row_overlap:{index}")
        normalized.append({"caption": text, "start": start, "end": end})
        previous_end = end
    return normalized


def readability_warnings(rows) -> list[str]:
    """Flag caption cards displayed too briefly to read (chars/second)."""
    warnings = []
    for index, row in enumerate(normalize_caption_rows(rows)):
        duration = row["end"] - row["start"]
        rate = len(row["caption"]) / duration
        if rate > MAX_READABLE_CHARS_PER_SECOND:
            warnings.append(
                f"caption_{index}_chars_per_second:{rate:.1f} "
                f"above {MAX_READABLE_CHARS_PER_SECOND:.0f}")
    return warnings


def _timestamp(seconds: float, separator: str) -> str:
    total_ms = int(round(seconds * 1000))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def format_srt(source) -> str:
    rows = normalize_caption_rows(source)
    blocks = [
        f"{index}\n{_timestamp(row['start'], ',')} --> "
        f"{_timestamp(row['end'], ',')}\n{row['caption']}"
        for index, row in enumerate(rows, start=1)
    ]
    return "\n\n".join(blocks) + "\n"


def _escape_vtt(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace("-->", "--&gt;"))


def format_vtt(source) -> str:
    rows = normalize_caption_rows(source)
    blocks = [
        f"{_timestamp(row['start'], '.')} --> {_timestamp(row['end'], '.')}\n"
        f"{_escape_vtt(row['caption'])}"
        for row in rows
    ]
    return "WEBVTT\n\n" + "\n\n".join(blocks) + "\n"


def write_subtitle_sidecars(source, media_path) -> dict:
    """Write ``<stem>.srt`` and ``<stem>.vtt`` beside ``media_path``."""
    media_path = Path(media_path)
    srt_path = media_path.with_suffix(".srt")
    vtt_path = media_path.with_suffix(".vtt")
    srt_path.write_text(format_srt(source), encoding="utf-8")
    vtt_path.write_text(format_vtt(source), encoding="utf-8")
    return {"srt": str(srt_path), "vtt": str(vtt_path),
            "readability_warnings": readability_warnings(source)}
