"""Prefer 45-60s Shorts by predicted narration length, without padding.

Production Shorts on 2027-01-02 shipped at ~34-38s: the authored supply
at the front of the catalogue carries ~100-111 narration words, while
duration-ready supply (~154-168 words) sits behind it.  Beat
``duration`` metadata (2.1s) is a renderer minimum, not the spoken
length, so it cannot be used to judge runtime; the final duration is
the narration audio.  This module therefore predicts runtime from
narration word count at the renderer's own pace estimate
(155 wpm at speed 1.0, studio voice speed 1.09, plus the renderer's
0.24s per-scene tail) and stable-reorders candidates so stories
predicted inside the agreed 45-60s experiment band are considered
first.

It never excludes, approves, renders or uploads anything, and never
sets ``publisher_eligible``: shorter stories remain in the list as
fallback so live uploads are not disrupted if in-band supply fails a
later gate, and over-60s predictions go last because they risk the
Shorts ceiling.  All quota/copyright/originality/publication gates
downstream are untouched.  Invalid or speechless candidates keep
their relative order in the fallback group (fail-soft ordering, never
a silent drop).
"""

from __future__ import annotations

import math
import re

TARGET_SECONDS = (45.0, 60.0)
# Renderer pace: narration_text.estimate_speech_seconds uses 155 wpm at
# speed 1.0; studio_renderer.render_short speaks at voice_speed 1.09
# and each scene lasts at least narration + 0.24s.
BASE_WPM = 155.0
VOICE_SPEED = 1.09
SCENE_TAIL_SECONDS = 0.24
WORDS_PER_SECOND = BASE_WPM / 60.0 * VOICE_SPEED


def predicted_seconds(story) -> float | None:
    """Predicted spoken runtime from narration words, or None.

    Returns None when the story carries no usable narration, so the
    caller can keep it in fallback order rather than guessing.
    """
    if not isinstance(story, dict):
        return None
    beats = story.get("story_beats")
    if not isinstance(beats, (list, tuple)) or not beats:
        return None
    words = 0
    scenes = 0
    for beat in beats:
        if not isinstance(beat, dict):
            continue
        speech = beat.get("speech")
        if not isinstance(speech, str) or not speech.strip():
            continue
        words += len(re.findall(r"\S+", speech))
        scenes += 1
    if not words or not scenes:
        return None
    seconds = words / WORDS_PER_SECOND + SCENE_TAIL_SECONDS * scenes
    return seconds if math.isfinite(seconds) and seconds > 0 else None


def _band_rank(seconds: float | None) -> int:
    """0 in-band, 1 near-under, 2 other/unknown, 3 over the ceiling."""
    if seconds is None:
        return 2
    low, high = TARGET_SECONDS
    if low <= seconds <= high:
        return 0
    if seconds > high:
        return 3
    if seconds >= low - 7.0:
        return 1
    return 2


def order_candidates_by_duration_band(stories):
    """Stable-reorder candidates toward the 45-60s band.

    Returns ``(ordered, summary)``.  The same story objects are
    returned, none added or removed, relative order preserved inside
    each band group.  ``summary`` counts predicted bands for logging;
    it grants no approval of any kind.
    """
    items = list(stories or [])
    ranked = []
    counts = {"in_band": 0, "near_under": 0, "fallback": 0, "over": 0}
    names = {0: "in_band", 1: "near_under", 2: "fallback", 3: "over"}
    for index, story in enumerate(items):
        seconds = predicted_seconds(story)
        rank = _band_rank(seconds)
        counts[names[rank]] += 1
        ranked.append((rank, index, story))
    ranked.sort(key=lambda row: (row[0], row[1]))
    ordered = [story for _, _, story in ranked]
    summary = {
        "target_seconds": list(TARGET_SECONDS),
        "total": len(items),
        **counts,
        "publisher_eligible": False,
    }
    return ordered, summary
