"""Spoken-form text preparation for local Kokoro narration (₹0, offline).

Kokoro has no SSML/emphasis tags: prosody comes from punctuation and
phrasing, and digits/symbols are read unreliably. This module converts a
caption/script string into the string actually sent to TTS. Caption text
itself is never mutated by callers; only the TTS input changes.

Research basis (2027-01-01): Shorts narration ~160-180 WPM overall,
sentences of 8-16 words, contractions and spoken numbers, punctuation as
the only prosody control. See tests/test_audio_chain.py.
"""
from __future__ import annotations

import re

_ONES = ("zero", "one", "two", "three", "four", "five", "six", "seven",
         "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen",
         "fifteen", "sixteen", "seventeen", "eighteen", "nineteen")
_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
         "eighty", "ninety")

# Abbreviations Kokoro tends to mangle or read letter-by-letter.
_ABBREVIATIONS = (
    (r"\bDr\.", "Doctor"), (r"\bMr\.", "Mister"), (r"\bMrs\.", "Missus"),
    (r"\bMs\.", "Miss"), (r"\bProf\.", "Professor"), (r"\bSr\.", "Senior"),
    (r"\bJr\.", "Junior"), (r"\bSt\.", "Saint"), (r"\bvs\.?", "versus"),
    (r"\bapprox\.?", "approximately"), (r"\be\.g\.", "for example"),
    (r"\bi\.e\.", "that is"), (r"\betc\.", "and so on"),
    (r"\bU\.S\.", "U S"), (r"\bU\.K\.", "U K"), (r"\bU\.N\.", "U N"),
)
# All-caps tokens pronounced as words; everything else <=4 letters is spaced.
_KEEP_CAPS = {"NASA", "OK", "AM", "PM", "TV", "PC", "ID"}
_CURRENCIES = {"₹": "rupees", "$": "dollars", "€": "euros", "£": "pounds"}


def _under_thousand(n: int) -> str:
    parts = []
    if n >= 100:
        parts.append(f"{_ONES[n // 100]} hundred")
        n %= 100
    if n >= 20:
        parts.append(_TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else ""))
    elif n:
        parts.append(_ONES[n])
    return " ".join(parts)


def number_to_words(n: int) -> str:
    """Cardinal words for 0..999,999,999; falls back to digits beyond."""
    if n < 0:
        return "minus " + number_to_words(-n)
    if n == 0:
        return "zero"
    if n > 999_999_999:
        return str(n)
    parts = []
    for value, label in ((1_000_000, "million"), (1_000, "thousand")):
        if n >= value:
            parts.append(f"{_under_thousand(n // value)} {label}")
            n %= value
    if n:
        parts.append(_under_thousand(n))
    return " ".join(parts)


def _year_to_words(n: int) -> str:
    if 2000 <= n <= 2009:
        return "two thousand" + (f" {_ONES[n - 2000]}" if n > 2000 else "")
    high, low = divmod(n, 100)
    if low == 0:
        return f"{number_to_words(high)} hundred"
    if low < 10:
        return f"{number_to_words(high)} oh {_ONES[low]}"
    return f"{number_to_words(high)} {number_to_words(low)}"


def _expand_number(match: re.Match) -> str:
    raw = (match.group(1) if match.lastindex else match.group(0))
    raw = raw.replace(",", "")
    if "." in raw:
        whole, frac = raw.split(".", 1)
        digits = " ".join(_ONES[int(d)] for d in frac)
        return f"{number_to_words(int(whole))} point {digits}"
    value = int(raw)
    if len(raw) == 4 and 1100 <= value <= 2099:
        return _year_to_words(value)
    return number_to_words(value)


def prepare_for_tts(text: str) -> str:
    """Return the spoken form of ``text`` for Kokoro. Pure, deterministic."""
    value = " ".join(str(text or "").split())
    if not value:
        return ""
    # Bracketed stage cues are read aloud or ignored, never obeyed.
    value = re.sub(r"\[[^\]]{0,40}\]", " ", value)
    for pattern, replacement in _ABBREVIATIONS:
        value = re.sub(pattern, replacement, value, flags=re.IGNORECASE)
    # Currency / percent before generic numbers so units attach correctly.
    for symbol, unit in _CURRENCIES.items():
        value = re.sub(re.escape(symbol) + r"\s?(\d[\d,]*(?:\.\d+)?)",
                       lambda m: f"{_expand_number(m)} {unit}", value)
    value = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s?%",
                   lambda m: f"{_expand_number(m)} percent", value)
    value = re.sub(r"\b\d[\d,]*(?:\.\d+)?\b", _expand_number, value)
    value = value.replace("&", " and ").replace("+", " plus ")
    value = value.replace("...", "…")
    value = re.sub(r"!{2,}", "!", value)
    value = re.sub(r"\?{2,}", "?", value)

    def _space_acronym(match: re.Match) -> str:
        token = match.group(0)
        return token if token in _KEEP_CAPS else " ".join(token)

    value = re.sub(r"\b[A-Z]{2,4}\b", _space_acronym, value)
    value = " ".join(value.split())
    if value and value[-1] not in ".!?…\"'”’)]":
        value += "."
    return value


def split_long_sentence(sentence: str, max_words: int = 24) -> list[str]:
    """Split an over-long sentence at clause boundaries for clean prosody."""
    words = str(sentence or "").split()
    if len(words) <= max_words:
        return [sentence] if sentence else []
    chunks, current = [], []
    for word in words:
        current.append(word)
        if len(current) >= 10 and word.endswith((",", ";", ":")):
            chunks.append(" ".join(current))
            current = []
        elif len(current) >= max_words:
            chunks.append(" ".join(current))
            current = []
    if current:
        if chunks and len(current) < 4:
            chunks[-1] += " " + " ".join(current)
        else:
            chunks.append(" ".join(current))
    return chunks


def estimate_speech_seconds(text: str, speed: float = 1.0,
                            base_wpm: float = 155.0) -> float:
    """Estimated narration seconds; base_wpm is Kokoro pace at speed 1.0."""
    words = len(re.findall(r"\S+", str(text or "")))
    if not words or speed <= 0 or base_wpm <= 0:
        return 0.0
    return words / (base_wpm * speed) * 60.0


def fit_voice_speed(base_speed: float, estimated_seconds: float,
                    max_duration: float | None, *, max_speed: float = 1.28,
                    min_speed: float = 0.92) -> float:
    """Speed needed to fit ``max_duration``, clamped to natural bounds.

    Never slows speech down to fill time and never exceeds ``max_speed``;
    if the cap still cannot be met the caller reports/validates as before.
    """
    speed = float(base_speed)
    if not max_duration or max_duration <= 0 or estimated_seconds <= max_duration:
        return speed
    needed = speed * (estimated_seconds / float(max_duration))
    return round(min(max(needed, min_speed), max_speed), 4)
