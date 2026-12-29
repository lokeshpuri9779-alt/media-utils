"""Offline validation of downloaded video candidates before ASTRA ingestion.

This module never downloads media. It only probes an existing local file with
FFprobe and returns bounded metadata for a later acceptance stage.
"""
import json
import math
import os
import subprocess
from pathlib import Path


MAX_FILE_BYTES = 200 * 1024 * 1024
MIN_DURATION_SECONDS = 1.0
MAX_DURATION_SECONDS = 15.0
MAX_WIDTH = 1920
MAX_HEIGHT = 1920
ALLOWED_CONTAINERS = {"mp4", "mov", "webm", "matroska"}
ALLOWED_VIDEO_CODECS = {"h264", "hevc", "vp9", "av1"}


class ClipValidationError(ValueError):
    """Candidate media did not satisfy the local validation contract."""


def probe_candidate(path, *, ffprobe="ffprobe", timeout_seconds=20):
    """Validate one local candidate and return metadata; never fetch remote URLs."""
    if not isinstance(path, (str, os.PathLike)):
        raise ClipValidationError("candidate path must be a local filesystem path")
    candidate = Path(path)
    try:
        if candidate.is_symlink():
            raise ClipValidationError("symbolic-link candidates are not accepted")
        resolved = candidate.resolve(strict=True)
        info = resolved.stat()
    except ClipValidationError:
        raise
    except (OSError, RuntimeError):
        raise ClipValidationError("candidate file is unavailable") from None
    if not resolved.is_file():
        raise ClipValidationError("candidate must be a regular file")
    if info.st_size <= 0 or info.st_size > MAX_FILE_BYTES:
        raise ClipValidationError("candidate file size is outside the allowed range")
    if not isinstance(timeout_seconds, (int, float)) or not 1 <= timeout_seconds <= 60:
        raise ClipValidationError("FFprobe timeout is outside the allowed range")

    command = [
        ffprobe, "-v", "error", "-show_entries",
        "format=duration,format_name:stream=codec_type,codec_name,width,height",
        "-of", "json", "-i", str(resolved),
    ]
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ClipValidationError("FFprobe could not inspect candidate: " + type(exc).__name__) from None
    if completed.returncode != 0:
        raise ClipValidationError("FFprobe rejected candidate media")
    try:
        data = json.loads(completed.stdout)
    except (TypeError, json.JSONDecodeError):
        raise ClipValidationError("FFprobe returned invalid metadata") from None
    if not isinstance(data, dict):
        raise ClipValidationError("FFprobe returned invalid metadata")

    fmt = data.get("format")
    streams = data.get("streams")
    if not isinstance(fmt, dict) or not isinstance(streams, list):
        raise ClipValidationError("candidate is missing format or stream metadata")
    names = {item.strip().lower() for item in str(fmt.get("format_name", "")).split(",") if item.strip()}
    if not names.intersection(ALLOWED_CONTAINERS):
        raise ClipValidationError("candidate container is not supported")
    try:
        duration = float(fmt["duration"])
    except (KeyError, TypeError, ValueError):
        raise ClipValidationError("candidate duration is missing or invalid") from None
    if not math.isfinite(duration) or not MIN_DURATION_SECONDS <= duration <= MAX_DURATION_SECONDS:
        raise ClipValidationError("candidate duration is outside the allowed range")

    video = [stream for stream in streams if isinstance(stream, dict)
             and stream.get("codec_type") == "video"]
    if len(video) != 1:
        raise ClipValidationError("candidate must contain exactly one video stream")
    stream = video[0]
    codec = str(stream.get("codec_name", "")).lower()
    if codec not in ALLOWED_VIDEO_CODECS:
        raise ClipValidationError("candidate video codec is not supported")
    try:
        width, height = int(stream["width"]), int(stream["height"])
    except (KeyError, TypeError, ValueError):
        raise ClipValidationError("candidate dimensions are missing or invalid") from None
    if not 256 <= width <= MAX_WIDTH or not 256 <= height <= MAX_HEIGHT:
        raise ClipValidationError("candidate dimensions are outside the allowed range")

    return {
        "valid": True,
        "path": str(resolved),
        "size_bytes": info.st_size,
        "duration_seconds": round(duration, 3),
        "width": width,
        "height": height,
        "container": sorted(names.intersection(ALLOWED_CONTAINERS))[0],
        "video_codec": codec,
        "audio_streams": sum(
            1 for item in streams
            if isinstance(item, dict) and item.get("codec_type") == "audio"
        ),
        "source": "local_ffprobe",
        "publication_approved": False,
    }
