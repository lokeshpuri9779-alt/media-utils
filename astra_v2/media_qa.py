"""Artifact-truth media QA: measure the encoded file, never trust the report.

Existing gates validate renderer self-reports (``output_contract``) or caption
manifests. This module probes the actual MP4 with ffprobe, full-decodes it
through black/freeze/silence detectors, and returns measured facts plus a
fail-closed verdict against an explicit, versioned spec profile. It grants no
publication approval; it only states what the artifact measurably is.

Profiles are additive: the current production profile describes what the
renderers emit today (1080x1920, 30 fps, <=60 s). The target profile encodes
the requested Shorts spec (1080x1920, 60 fps, 55-60 s) so renders can be
validated against it before any production default is flipped. The volume
profile is an opt-in 1080x1920, 30 fps, 45-60 s alternative for
volume+retention testing; it likewise changes no production default.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

PROFILES = {
    "shorts_1080x1920_30fps_max60_v1": {
        "width": 1080, "height": 1920, "fps": 30.0, "fps_tolerance": 0.01,
        "min_duration_seconds": 0.0, "min_inclusive": False,
        "max_duration_seconds": 60.0, "max_inclusive": True,
        "video_codec": "h264", "pixel_format": "yuv420p", "audio_codec": "aac",
    },
    "shorts_target_1080x1920_60fps_55_60_v1": {
        "width": 1080, "height": 1920, "fps": 60.0, "fps_tolerance": 0.01,
        "min_duration_seconds": 55.0, "min_inclusive": True,
        "max_duration_seconds": 60.0, "max_inclusive": True,
        "video_codec": "h264", "pixel_format": "yuv420p", "audio_codec": "aac",
        # Post-encode loudness bounds (renderers master to -14 LUFS).
        # Only profiles declaring bounds fail closed on loudness; the
        # current production profile stays report-only so no existing
        # render gate changes behaviour.
        "loudness_min_lufs": -16.0, "loudness_max_lufs": -12.0,
        "true_peak_max_dbtp": -1.0,
    },
    # Opt-in volume+retention profile (45-60 s at 30 fps). Additive only:
    # selected explicitly via --profile / validate_*; never the default.
    # Loudness bounds match the target profile, so it fails closed on
    # out-of-bounds or unmeasurable loudness exactly as that profile does.
    "shorts_volume_1080x1920_30fps_45_60_v1": {
        "width": 1080, "height": 1920, "fps": 30.0, "fps_tolerance": 0.01,
        "min_duration_seconds": 45.0, "min_inclusive": True,
        "max_duration_seconds": 60.0, "max_inclusive": True,
        "video_codec": "h264", "pixel_format": "yuv420p", "audio_codec": "aac",
        "loudness_min_lufs": -16.0, "loudness_max_lufs": -12.0,
        "true_peak_max_dbtp": -1.0,
    },
}
DEFAULT_PROFILE = "shorts_1080x1920_30fps_max60_v1"
TARGET_PROFILE = "shorts_target_1080x1920_60fps_55_60_v1"
VOLUME_PROFILE = "shorts_volume_1080x1920_30fps_45_60_v1"


class MediaQAError(RuntimeError):
    """Raised when the artifact cannot be measured at all."""


def _fps_from_rate(rate) -> float | None:
    try:
        numerator, _, denominator = str(rate).partition("/")
        value = float(numerator) / float(denominator or 1)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return value if math.isfinite(value) and value > 0 else None


def parse_probe(payload: dict) -> dict:
    """Reduce an ffprobe JSON payload to measured facts (pure, testable)."""
    streams = payload.get("streams") if isinstance(payload, dict) else None
    if not isinstance(streams, list):
        raise MediaQAError("ffprobe_payload_invalid")
    video = [s for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"]
    audio = [s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"]
    fmt = payload.get("format") if isinstance(payload.get("format"), dict) else {}
    measured: dict = {
        "video_streams": len(video),
        "audio_streams": len(audio),
        "format_name": fmt.get("format_name"),
    }
    try:
        measured["duration_seconds"] = float(fmt["duration"])
    except (KeyError, TypeError, ValueError):
        measured["duration_seconds"] = None
    if video:
        stream = video[0]
        measured.update({
            "width": stream.get("width"),
            "height": stream.get("height"),
            "fps": _fps_from_rate(stream.get("avg_frame_rate"))
                   or _fps_from_rate(stream.get("r_frame_rate")),
            "video_codec": str(stream.get("codec_name") or "").lower() or None,
            "pixel_format": str(stream.get("pix_fmt") or "").lower() or None,
        })
    if audio:
        stream = audio[0]
        try:
            sample_rate = int(stream["sample_rate"])
        except (KeyError, TypeError, ValueError):
            sample_rate = None
        measured.update({
            "audio_codec": str(stream.get("codec_name") or "").lower() or None,
            "audio_sample_rate": sample_rate,
            "audio_channels": stream.get("channels"),
        })
    return measured


def validate_measured(measured: dict, profile: str = DEFAULT_PROFILE) -> dict:
    """Fail-closed verdict on measured facts. Missing facts are failures."""
    if profile not in PROFILES:
        raise ValueError("media_qa_profile_unsupported")
    spec = PROFILES[profile]
    failures: list[str] = []
    warnings: list[str] = []

    def require(key):
        value = measured.get(key)
        if value is None:
            failures.append(f"missing:{key}")
        return value

    if require("video_streams") != 1:
        failures.append(f"video_streams:{measured.get('video_streams')} expected 1")
    if require("audio_streams") != 1:
        failures.append(f"audio_streams:{measured.get('audio_streams')} expected 1")
    width, height = require("width"), require("height")
    if (width, height) != (spec["width"], spec["height"]):
        failures.append(f"resolution:{width}x{height} expected {spec['width']}x{spec['height']}")
    fps = require("fps")
    if fps is not None and abs(float(fps) - spec["fps"]) > spec["fps_tolerance"]:
        failures.append(f"fps:{fps} expected {spec['fps']}")
    duration = require("duration_seconds")
    if duration is not None:
        duration = float(duration)
        lower_ok = duration >= spec["min_duration_seconds"] if spec["min_inclusive"] \
            else duration > spec["min_duration_seconds"]
        upper_ok = duration <= spec["max_duration_seconds"] if spec["max_inclusive"] \
            else duration < spec["max_duration_seconds"]
        if not (lower_ok and upper_ok):
            failures.append(
                f"duration:{duration:.3f}s outside "
                f"{spec['min_duration_seconds']}-{spec['max_duration_seconds']}s")
    codec = require("video_codec")
    if codec is not None and codec not in {"h264", "libx264", "avc1"}:
        failures.append(f"video_codec:{codec} expected {spec['video_codec']}")
    pix = require("pixel_format")
    if pix is not None and pix != spec["pixel_format"]:
        failures.append(f"pixel_format:{pix} expected {spec['pixel_format']}")
    audio_codec = require("audio_codec")
    if audio_codec is not None and audio_codec != spec["audio_codec"]:
        failures.append(f"audio_codec:{audio_codec} expected {spec['audio_codec']}")
    sample_rate = require("audio_sample_rate")
    if sample_rate is not None and int(sample_rate) < 48000:
        warnings.append(f"audio_sample_rate:{sample_rate} below 48000")
    # Loudness: judged only when the profile declares bounds AND the
    # artifact was measured (validate_media_file measures by default and
    # fails closed there if measurement is impossible under such a
    # profile). Report-only otherwise.
    if "loudness_min_lufs" in spec and measured.get("loudness_lufs") is not None:
        loudness = float(measured["loudness_lufs"])
        if not spec["loudness_min_lufs"] <= loudness <= spec["loudness_max_lufs"]:
            failures.append(
                f"loudness:{loudness:.1f} LUFS outside "
                f"{spec['loudness_min_lufs']}..{spec['loudness_max_lufs']}")
        true_peak = measured.get("true_peak_dbtp")
        if true_peak is not None and float(true_peak) > spec["true_peak_max_dbtp"]:
            failures.append(
                f"true_peak:{float(true_peak):.1f} dBTP above "
                f"{spec['true_peak_max_dbtp']}")
    return {"profile": profile, "pass": not failures,
            "failures": failures, "warnings": warnings}


_EVENT = re.compile(r"(black|freeze|silence)_(start|end|duration):\s*([0-9]+(?:\.[0-9]+)?)")


def parse_defect_log(stderr: str) -> dict:
    """Parse blackdetect/freezedetect/silencedetect events (pure, testable)."""
    events: dict[str, list[dict]] = {"black": [], "freeze": [], "silence": []}
    open_events: dict[str, float] = {}
    for kind, phase, raw in _EVENT.findall(stderr or ""):
        value = float(raw)
        if phase == "start":
            open_events[kind] = value
        elif phase == "end" and kind in open_events:
            start = open_events.pop(kind)
            events[kind].append({"start": start, "end": value,
                                  "duration": round(value - start, 3)})
        elif phase == "duration" and kind in open_events:
            start = open_events.pop(kind)
            events[kind].append({"start": start, "end": round(start + value, 3),
                                  "duration": value})
    for kind, start in open_events.items():
        events[kind].append({"start": start, "end": None, "duration": None})
    return events


def _run(command: list[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout)


def probe_media(path, *, ffprobe: str = "ffprobe", timeout: int = 60) -> dict:
    if shutil.which(ffprobe) is None:
        raise MediaQAError("ffprobe_not_available")
    result = _run([ffprobe, "-v", "error", "-show_streams", "-show_format",
                   "-of", "json", str(path)], timeout)
    if result.returncode != 0:
        raise MediaQAError(f"ffprobe_failed:{result.stderr.strip()[:200]}")
    try:
        return parse_probe(json.loads(result.stdout))
    except ValueError as exc:
        raise MediaQAError("ffprobe_output_unparseable") from exc


def defect_scan(path, *, ffmpeg: str = "ffmpeg", timeout: int = 600,
                black_min_seconds: float = 0.5, freeze_min_seconds: float = 2.0,
                silence_min_seconds: float = 2.2) -> dict:
    """Full-decode the artifact once, detecting black/frozen/silent spans."""
    if shutil.which(ffmpeg) is None:
        raise MediaQAError("ffmpeg_not_available")
    command = [
        ffmpeg, "-v", "info", "-i", str(path),
        "-vf", f"blackdetect=d={black_min_seconds}:pix_th=0.10,"
               f"freezedetect=n=-60dB:d={freeze_min_seconds}",
        "-af", f"silencedetect=noise=-50dB:d={silence_min_seconds}",
        "-f", "null", "-",
    ]
    result = _run(command, timeout)
    if result.returncode != 0:
        raise MediaQAError(f"ffmpeg_decode_failed:{result.stderr.strip()[-200:]}")
    return parse_defect_log(result.stderr)


def parse_loudnorm_log(stderr: str) -> dict | None:
    """Extract measured loudness from ffmpeg loudnorm JSON (pure)."""
    blocks = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr or "", re.DOTALL)
    for block in reversed(blocks):
        try:
            payload = json.loads(block)
            loudness = float(payload["input_i"])
            true_peak = float(payload["input_tp"])
        except (KeyError, TypeError, ValueError):
            continue
        if math.isfinite(loudness) and math.isfinite(true_peak):
            return {"loudness_lufs": loudness, "true_peak_dbtp": true_peak}
    return None


def measure_loudness(path, *, ffmpeg: str = "ffmpeg", timeout: int = 300) -> dict:
    """Measure integrated loudness/true peak of the encoded audio.

    Post-encode verification (audit req. 5): mastering targets -14 LUFS,
    but nothing checked the artifact actually landed there.
    """
    if shutil.which(ffmpeg) is None:
        raise MediaQAError("ffmpeg_not_available")
    result = _run([
        ffmpeg, "-v", "info", "-i", str(path), "-vn",
        "-af", "loudnorm=I=-14:TP=-1.0:LRA=11:print_format=json",
        "-f", "null", "-",
    ], timeout)
    if result.returncode != 0:
        raise MediaQAError(f"ffmpeg_loudness_failed:{result.stderr.strip()[-200:]}")
    measured = parse_loudnorm_log(result.stderr)
    if measured is None:
        raise MediaQAError("loudness_unmeasurable")
    return measured


def sha256_file(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


# Report-only motion-diversity measurement (2027-01-01 shadow comparison):
# a published Short measured median frame-diff 0.40 at this 5 fps sampling
# (near-static: same pose and background, only captions changing) vs 4.37
# for the animated Banyan pilot, same method. Freeze detection misses this
# because captions change.
# This metric flags that class; it never fails a profile by itself.
NEAR_STATIC_MEDIAN_DIFF = 1.0


def summarize_frame_diffs(diffs) -> dict:
    """Summarise per-frame mean absolute differences (pure, testable)."""
    values = sorted(float(d) for d in diffs)
    if not values:
        return {"frames_compared": 0, "mean_frame_diff": None,
                "median_frame_diff": None, "near_static": None}
    n = len(values)
    median = values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2
    return {"frames_compared": n,
            "mean_frame_diff": round(sum(values) / n, 4),
            "median_frame_diff": round(median, 4),
            "near_static": median < NEAR_STATIC_MEDIAN_DIFF}


def measure_motion(path, *, ffmpeg: str = "ffmpeg", timeout: int = 300,
                   width: int = 72, height: int = 128, sample_fps: int = 5) -> dict:
    """Measure motion from decoded frames; raises MediaQAError if unreadable."""
    if shutil.which(ffmpeg) is None:
        raise MediaQAError(f"ffmpeg_not_found:{ffmpeg}")
    frame_size = width * height
    command = [ffmpeg, "-v", "error", "-i", str(path),
               "-vf", f"fps={sample_fps},scale={width}:{height},format=gray",
               "-f", "rawvideo", "-"]
    try:
        proc = subprocess.run(command, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MediaQAError(f"motion_measure_failed:{exc}") from exc
    if proc.returncode != 0 or len(proc.stdout) < frame_size * 2:
        raise MediaQAError("motion_measure_failed:no_frames")
    diffs = []
    previous = None
    # Sample every 7th pixel: same distribution, ~7x cheaper, still exact
    # enough to separate near-static (~0.4) from animated (~4.4) renders.
    for offset in range(0, len(proc.stdout) - frame_size + 1, frame_size):
        frame = proc.stdout[offset:offset + frame_size:7]
        if previous is not None:
            diffs.append(sum(abs(a - b) for a, b in zip(frame, previous))
                         / len(frame))
        previous = frame
    return summarize_frame_diffs(diffs)


def validate_media_file(path, *, profile: str = DEFAULT_PROFILE,
                        defect_scan_enabled: bool = True,
                        loudness_enabled: bool = True,
                        motion_enabled: bool = False,
                        ffprobe: str = "ffprobe", ffmpeg: str = "ffmpeg") -> dict:
    """Measure and judge one artifact. Never raises for bad media; fails closed."""
    path = Path(path)
    report: dict = {"path": str(path), "profile": profile, "pass": False,
                    "failures": [], "warnings": [], "measured": None,
                    "defects": None, "loudness": None, "motion": None,
                    "sha256": None, "size_bytes": None,
                    "production_approved": False, "publisher_eligible": False}
    if not path.is_file():
        report["failures"].append("artifact_missing")
        return report
    report["size_bytes"] = path.stat().st_size
    if report["size_bytes"] <= 10_000:
        report["failures"].append(f"artifact_too_small:{report['size_bytes']}")
    report["sha256"] = sha256_file(path)
    try:
        measured = probe_media(path, ffprobe=ffprobe)
    except MediaQAError as exc:
        report["failures"].append(str(exc))
        return report
    report["measured"] = measured
    if loudness_enabled and measured.get("audio_streams"):
        try:
            loudness = measure_loudness(path, ffmpeg=ffmpeg)
            report["loudness"] = loudness
            measured.update(loudness)
        except MediaQAError as exc:
            # Fail closed only where the profile declares loudness bounds;
            # otherwise loudness is report-only and must not break gates.
            if "loudness_min_lufs" in PROFILES.get(profile, {}):
                report["failures"].append(str(exc))
            else:
                report["warnings"].append(str(exc))
    verdict = validate_measured(measured, profile)
    report["failures"].extend(verdict["failures"])
    report["warnings"].extend(verdict["warnings"])
    if defect_scan_enabled:
        try:
            defects = defect_scan(path, ffmpeg=ffmpeg)
        except MediaQAError as exc:
            report["failures"].append(str(exc))
            return report
        report["defects"] = defects
        for kind in ("black", "freeze", "silence"):
            for event in defects[kind]:
                report["failures"].append(
                    f"defect_{kind}:{event['start']}s duration={event['duration']}")
    if motion_enabled:
        try:
            report["motion"] = measure_motion(path, ffmpeg=ffmpeg)
            if report["motion"].get("near_static"):
                report["warnings"].append(
                    "near_static_motion:median_frame_diff="
                    f"{report['motion']['median_frame_diff']}")
        except MediaQAError as exc:
            report["warnings"].append(str(exc))
    report["pass"] = not report["failures"]
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    parser.add_argument("--profile", default=DEFAULT_PROFILE, choices=sorted(PROFILES))
    parser.add_argument("--no-defect-scan", action="store_true")
    parser.add_argument("--no-loudness", action="store_true")
    parser.add_argument("--motion", action="store_true",
                        help="also measure report-only motion diversity")
    args = parser.parse_args(argv)
    report = validate_media_file(args.path, profile=args.profile,
                                 defect_scan_enabled=not args.no_defect_scan,
                                 loudness_enabled=not args.no_loudness,
                                 motion_enabled=args.motion)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
