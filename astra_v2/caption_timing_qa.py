"""Caption manifest vs recognized word-timing consistency check.

Caption timing in the caption lane is a character-weighted estimate, not
forced alignment, and QA never compared manifest windows against ASR word
times (audit req. 5). This pure checker takes manifest rows
(``{"caption", "start", "end"}``) plus word timings as produced by a
word-timestamp ASR pass (``{"word", "start", "end"}``), aligns them by
normalized word sequence, and flags per-caption drift beyond a threshold.

It only reports; it grants no approval and never rewrites timings.
"""
from __future__ import annotations

import math
import re

from astra_v2.subtitle_export import normalize_caption_rows

DEFAULT_DRIFT_THRESHOLD_SECONDS = 0.35
_WORD = re.compile(r"[a-z0-9']+")


def _normalize_word(word) -> str:
    return "".join(_WORD.findall(str(word or "").lower()))


def _normalize_word_timings(word_timings) -> list[dict]:
    if not isinstance(word_timings, list) or not word_timings:
        raise ValueError("word_timings_missing")
    rows = []
    previous_start = 0.0
    for index, row in enumerate(word_timings):
        if not isinstance(row, dict):
            raise ValueError(f"word_timing_invalid:{index}")
        word = _normalize_word(row.get("word"))
        try:
            start = float(row["start"])
            end = float(row["end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"word_timing_invalid:{index}") from exc
        if not word or not (math.isfinite(start) and math.isfinite(end)) \
                or start < 0 or end < start or start < previous_start - 1e-9:
            raise ValueError(f"word_timing_invalid:{index}")
        rows.append({"word": word, "start": start, "end": end})
        previous_start = start
    return rows


def compare_caption_timing(manifest, word_timings,
                           drift_threshold_seconds: float =
                           DEFAULT_DRIFT_THRESHOLD_SECONDS) -> dict:
    """Flag caption windows whose edges drift from recognized speech.

    Alignment is by word sequence: manifest words and ASR words must match
    exactly after normalization, otherwise the result fails closed with
    ``word_sequence_mismatch`` (drift numbers would be meaningless).
    """
    if not math.isfinite(float(drift_threshold_seconds)) \
            or float(drift_threshold_seconds) <= 0:
        raise ValueError("drift_threshold_invalid")
    captions = normalize_caption_rows(manifest)
    words = _normalize_word_timings(word_timings)
    manifest_words = [_normalize_word(w) for row in captions
                      for w in row["caption"].split()]
    manifest_words = [w for w in manifest_words if w]
    asr_words = [row["word"] for row in words]
    report: dict = {
        "pass": False,
        "drift_threshold_seconds": float(drift_threshold_seconds),
        "caption_count": len(captions),
        "manifest_word_count": len(manifest_words),
        "asr_word_count": len(asr_words),
        "failures": [],
        "captions": [],
        "max_abs_drift_seconds": None,
        "publisher_eligible": False,
    }
    if manifest_words != asr_words:
        report["failures"].append(
            f"word_sequence_mismatch:manifest={len(manifest_words)} "
            f"asr={len(asr_words)}")
        return report
    cursor = 0
    max_drift = 0.0
    for index, row in enumerate(captions):
        count = len([w for w in (_normalize_word(t)
                                 for t in row["caption"].split()) if w])
        span = words[cursor:cursor + count]
        cursor += count
        start_drift = round(row["start"] - span[0]["start"], 3)
        end_drift = round(row["end"] - span[-1]["end"], 3)
        drift = max(abs(start_drift), abs(end_drift))
        max_drift = max(max_drift, drift)
        flagged = drift > float(drift_threshold_seconds)
        report["captions"].append({
            "index": index, "caption": row["caption"],
            "manifest_start": row["start"], "manifest_end": row["end"],
            "asr_start": span[0]["start"], "asr_end": span[-1]["end"],
            "start_drift_seconds": start_drift,
            "end_drift_seconds": end_drift,
            "flagged": flagged,
        })
        if flagged:
            report["failures"].append(
                f"caption_{index}_drift:{drift:.3f}s above "
                f"{float(drift_threshold_seconds):.3f}s")
    report["max_abs_drift_seconds"] = round(max_drift, 3)
    report["pass"] = not report["failures"]
    return report
