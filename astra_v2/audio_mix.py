"""Pure-numpy narration/mix helpers: silence, levels, ducking (₹0).

Targets from 2027-01-01 Shorts audio research: first word <=0.3s,
sentence gaps 0.18-0.35s, no dead air >~0.6s, consistent speech level
sentence-to-sentence (YouTube Stable Volume flattens big swings anyway),
music ducked ~7 dB additional under speech with slow release.
"""
from __future__ import annotations

import math

import numpy as np


def peak_dbfs(samples) -> float:
    peak = float(np.max(np.abs(np.asarray(samples, dtype=np.float64)))) \
        if len(samples) else 0.0
    return round(20 * math.log10(max(peak, 1e-9)), 2)


def rms_dbfs(samples) -> float:
    data = np.asarray(samples, dtype=np.float64)
    if not len(data):
        return -180.0
    rms = float(np.sqrt(np.mean(data ** 2)))
    return round(20 * math.log10(max(rms, 1e-9)), 2)


def _frame_mask(samples, rate: int, threshold_db: float,
                frame_seconds: float = 0.01) -> tuple[np.ndarray, int]:
    data = np.asarray(samples, dtype=np.float64)
    frame = max(1, int(frame_seconds * rate))
    count = int(math.ceil(len(data) / frame)) if len(data) else 0
    if not count:
        return np.zeros(0, dtype=bool), frame
    padded = np.pad(data, (0, count * frame - len(data)))
    rms = np.sqrt(np.mean(padded.reshape(count, frame) ** 2, axis=1))
    return rms >= 10 ** (threshold_db / 20), frame


def trim_silence(samples, rate: int, *, threshold_db: float = -45.0,
                 keep_head_seconds: float = 0.03,
                 keep_tail_seconds: float = 0.05) -> np.ndarray:
    """Trim chunk head/tail silence, keeping small pads around word edges."""
    data = np.asarray(samples, dtype=np.float32)
    mask, frame = _frame_mask(data, rate, threshold_db)
    active = np.flatnonzero(mask)
    if not len(active):
        return data
    start = max(0, int(active[0] * frame - keep_head_seconds * rate))
    end = min(len(data), int((active[-1] + 1) * frame + keep_tail_seconds * rate))
    return data[start:end]


def silence_gaps(samples, rate: int, *, threshold_db: float = -45.0,
                 min_gap_seconds: float = 0.3) -> list[tuple[float, float]]:
    """(start, duration) of internal silence gaps >= min_gap_seconds."""
    mask, frame = _frame_mask(samples, rate, threshold_db)
    gaps, run_start = [], None
    for index, active in enumerate(mask):
        if not active and run_start is None:
            run_start = index
        elif active and run_start is not None:
            duration = (index - run_start) * frame / rate
            if duration >= min_gap_seconds and run_start > 0:
                gaps.append((round(run_start * frame / rate, 3),
                             round(duration, 3)))
            run_start = None
    return gaps


def compress_silence(samples, rate: int, *, max_gap_seconds: float = 0.38,
                     target_gap_seconds: float = 0.26,
                     threshold_db: float = -45.0) -> np.ndarray:
    """Shorten internal dead air > max_gap to target_gap; keep word edges."""
    data = np.asarray(samples, dtype=np.float32)
    mask, frame = _frame_mask(data, rate, threshold_db)
    if not len(mask):
        return data
    keep = np.ones(len(data), dtype=bool)
    run_start = None
    for index, active in enumerate(list(mask) + [True]):
        if not active and run_start is None:
            run_start = index
        elif active and run_start is not None:
            gap_frames = index - run_start
            if run_start > 0 and gap_frames * frame / rate > max_gap_seconds:
                keep_frames = int(target_gap_seconds * rate / frame)
                # Keep half the target at each edge so onsets aren't clipped.
                drop_start = (run_start + keep_frames // 2) * frame
                drop_end = min(len(data),
                               (index - (keep_frames - keep_frames // 2)) * frame)
                if drop_end > drop_start:
                    keep[drop_start:drop_end] = False
            run_start = None
    return data[keep]


def normalize_speech_rms(samples, *, target_rms_db: float = -19.0,
                         peak_ceiling: float = 0.89) -> np.ndarray:
    """Consistent speech level by RMS (not peak), with a peak ceiling.

    Peak-only normalization makes a whispered scene and a shouted scene
    land at the same peak but very different perceived loudness.
    """
    data = np.asarray(samples, dtype=np.float32)
    if not len(data):
        return data
    rms = float(np.sqrt(np.mean(data.astype(np.float64) ** 2)))
    peak = float(np.max(np.abs(data)))
    if rms <= 0 or peak <= 0:
        return data
    gain = min(10 ** (target_rms_db / 20) / rms, peak_ceiling / peak)
    return (data * gain).astype(np.float32)


def ducking_envelope(sample_count: int, rate: int,
                     windows: list[tuple[float, float]], *,
                     depth_db: float = 7.0, attack_seconds: float = 0.12,
                     release_seconds: float = 0.5,
                     hold_seconds: float = 0.25) -> np.ndarray:
    """Music gain envelope: pre-duck before speech, slow release after.

    ``windows`` are (voice_start, voice_end) seconds. Exact TTS timings
    beat sidechain guesswork; hold keeps the bed down through short pauses.
    """
    floor = 10 ** (-abs(depth_db) / 20)
    envelope = np.ones(sample_count, dtype=np.float32)
    if sample_count <= 0:
        return envelope
    t = np.arange(sample_count, dtype=np.float32) / rate
    for start, end in windows:
        attack = np.clip((t - (start - attack_seconds)) / attack_seconds, 0, 1)
        release_start = end + hold_seconds
        release = np.clip((release_start + release_seconds - t)
                          / release_seconds, 0, 1)
        env = np.minimum(attack, release)
        envelope = np.minimum(envelope, 1 - (1 - floor) * env)
    return envelope


def soft_cap(samples, ceiling: float = 0.12) -> np.ndarray:
    """Tanh soft ceiling for SFX bus so stacked hits can't spike."""
    data = np.asarray(samples, dtype=np.float32)
    if ceiling <= 0:
        raise ValueError("ceiling must be positive")
    return (ceiling * np.tanh(data / ceiling)).astype(np.float32)
