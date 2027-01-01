"""Report-only audio QA for narration plans and mixes (₹0).

Complements astra_v2.media_qa (artifact loudness/defects) with
pre-encode checks from plan audio arrays: speech level consistency,
dead-air gaps, first-word onset and overall narration pace.
Never grants publication approval.
"""
from __future__ import annotations

import re
import wave
from pathlib import Path

import numpy as np

from astra_v2.audio_mix import peak_dbfs, rms_dbfs, silence_gaps

MAX_GAP_SECONDS = 0.6
FIRST_WORD_MAX_SECONDS = 0.3
WPM_BAND = (140.0, 195.0)


def analyze_plan_audio(plan, rate: int) -> dict:
    scenes, warnings = [], []
    total_words, first_onset, last_end = 0, None, 0.0
    for index, scene in enumerate(plan or []):
        audio = np.asarray(scene.get("audio", []), dtype=np.float32)
        words = len(re.findall(r"\S+", str(scene.get("speech") or "")))
        total_words += words
        voice_start = float(scene.get("voice_start", scene.get("start", 0.0)))
        if first_onset is None and len(audio):
            first_onset = voice_start
        if len(audio):
            last_end = max(last_end, voice_start + len(audio) / rate)
        gaps = silence_gaps(audio, rate, min_gap_seconds=MAX_GAP_SECONDS)
        for start, duration in gaps:
            warnings.append(
                f"scene {index}: {duration:.2f}s dead air at {start:.2f}s")
        scenes.append({"index": index, "words": words,
                       "rms_dbfs": rms_dbfs(audio),
                       "peak_dbfs": peak_dbfs(audio),
                       "dead_air_gaps": gaps})
    overall_wpm = (total_words / last_end * 60.0) if last_end > 0 else 0.0
    if first_onset is not None and first_onset > FIRST_WORD_MAX_SECONDS:
        warnings.append(f"first word at {first_onset:.2f}s "
                        f"(> {FIRST_WORD_MAX_SECONDS}s)")
    if total_words and not WPM_BAND[0] <= overall_wpm <= WPM_BAND[1]:
        warnings.append(f"overall pace {overall_wpm:.0f} WPM outside "
                        f"{WPM_BAND[0]:.0f}-{WPM_BAND[1]:.0f}")
    levels = [s["rms_dbfs"] for s in scenes if s["words"]]
    if levels and max(levels) - min(levels) > 6.0:
        warnings.append("scene speech RMS spread "
                        f"{max(levels) - min(levels):.1f} dB (> 6 dB)")
    return {"scenes": scenes, "total_words": total_words,
            "first_word_onset_seconds": first_onset,
            "overall_wpm": round(overall_wpm, 1),
            "warnings": warnings, "publisher_eligible": False}


def analyze_mix_wav(path: str | Path) -> dict:
    with wave.open(str(path), "rb") as handle:
        rate, channels = handle.getframerate(), handle.getnchannels()
        frames = handle.readframes(handle.getnframes())
    data = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    gaps = silence_gaps(data, rate, threshold_db=-50.0,
                        min_gap_seconds=MAX_GAP_SECONDS)
    return {"sample_rate": rate, "channels": channels,
            "duration_seconds": round(len(data) / rate, 3) if rate else 0.0,
            "rms_dbfs": rms_dbfs(data), "peak_dbfs": peak_dbfs(data),
            "dead_air_gaps": gaps, "publisher_eligible": False}
