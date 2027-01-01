"""Two-pass loudness mastering to the YouTube playback reference (₹0).

YouTube does not publish a loudness figure; independent measurement
(2026) puts playback normalization at -14 LUFS, turn-down only, so a
quieter upload simply plays quieter than its neighbours. Single-pass
ffmpeg loudnorm is dynamic and routinely lands ~1 LU off; two-pass
linear mode applies one constant gain and lands on target.

Master spec: I=-14 LUFS, TP=-1.5 dBTP (transcode headroom), LRA=9,
48 kHz out (YouTube recommended upload encoding settings).
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

TARGET_I = -14.0
TARGET_TP = -1.5
TARGET_LRA = 9.0
OUTPUT_RATE = 48000


def parse_loudnorm_measurement(stderr: str) -> dict | None:
    """Extract the full loudnorm JSON block from ffmpeg stderr."""
    match = re.search(r"\{\s*\"input_i\".*?\}", stderr or "", re.DOTALL)
    if not match:
        return None
    try:
        raw = json.loads(match.group(0))
        return {key: float(raw[key]) for key in (
            "input_i", "input_tp", "input_lra", "input_thresh",
            "target_offset")}
    except (KeyError, TypeError, ValueError):
        return None


def single_pass_filter(target_i: float = TARGET_I, target_tp: float = TARGET_TP,
                       target_lra: float = TARGET_LRA) -> str:
    return (f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra},"
            f"aresample={OUTPUT_RATE}")


def build_linear_filter(measured: dict, target_i: float = TARGET_I,
                        target_tp: float = TARGET_TP,
                        target_lra: float = TARGET_LRA) -> str:
    return (
        f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}"
        f":measured_I={measured['input_i']:.2f}"
        f":measured_TP={measured['input_tp']:.2f}"
        f":measured_LRA={measured['input_lra']:.2f}"
        f":measured_thresh={measured['input_thresh']:.2f}"
        f":offset={measured['target_offset']:.2f}"
        f":linear=true,aresample={OUTPUT_RATE}")


def measure_loudness(ffmpeg: str, path: str | Path) -> dict:
    """Measure integrated loudness/true peak; raise on failure."""
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path), "-vn",
         "-af", f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA=11:print_format=json",
         "-f", "null", "-"],
        capture_output=True, text=True)
    measured = parse_loudnorm_measurement(result.stderr)
    if measured is None:
        raise RuntimeError(f"loudness measurement failed for {path}")
    return measured


def normalize_audio_file(ffmpeg: str, source: str | Path,
                         target: str | Path, *,
                         target_i: float = TARGET_I,
                         target_tp: float = TARGET_TP) -> dict:
    """Two-pass linear loudnorm ``source`` -> ``target`` (48 kHz WAV).

    Returns before/after measurements. Raises on any failure so callers
    can fall back to the single-pass encode filter explicitly.
    """
    source, target = Path(source), Path(target)
    before = measure_loudness(ffmpeg, source)
    audio_filter = build_linear_filter(before, target_i, target_tp)
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
         "-i", str(source), "-vn", "-af", audio_filter,
         "-ar", str(OUTPUT_RATE), "-c:a", "pcm_s16le", str(target)],
        capture_output=True, text=True)
    if result.returncode != 0 or not target.exists():
        raise RuntimeError(
            f"loudness normalization failed: {result.stderr.strip()[:300]}")
    after = measure_loudness(ffmpeg, target)
    return {"before_lufs": before["input_i"], "before_tp": before["input_tp"],
            "after_lufs": after["input_i"], "after_tp": after["input_tp"],
            "target_i": target_i, "target_tp": target_tp,
            "sample_rate": OUTPUT_RATE, "mode": "two_pass_linear"}
