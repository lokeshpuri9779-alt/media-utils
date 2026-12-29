"""Build a provenance receipt for a locally validated Agnes clip.

No network access or media download occurs here. The caller must provide a
local candidate path obtained through a separately authorized workflow.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path


MAX_FRAME_PNG_BYTES = 16 * 1024 * 1024


class ClipReceiptError(ValueError):
    """A validated candidate could not be fingerprinted safely."""


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _decoded_frame_fingerprint(path, timestamp, *, ffmpeg, timeout_seconds):
    command = [
        ffmpeg, "-nostdin", "-v", "error", "-ss", str(timestamp),
        "-i", str(path), "-frames:v", "1", "-threads", "1",
        "-f", "image2pipe", "-vcodec", "png", "pipe:1",
    ]
    try:
        completed = subprocess.run(
            command, capture_output=True, timeout=timeout_seconds, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ClipReceiptError("FFmpeg sample extraction failed: " + type(exc).__name__) from None
    if completed.returncode != 0 or not completed.stdout:
        raise ClipReceiptError("FFmpeg could not decode a sample frame")
    if len(completed.stdout) > MAX_FRAME_PNG_BYTES:
        raise ClipReceiptError("decoded sample frame exceeded the size limit")

    try:
        from io import BytesIO
        from PIL import Image
        with Image.open(BytesIO(completed.stdout)) as frame:
            decoded = frame.convert("RGB")
            dimensions = decoded.size
            fingerprint = hashlib.sha256(
                str(dimensions).encode("ascii") + b"\\0" + decoded.tobytes()
            ).hexdigest()
    except (OSError, ValueError, TypeError):
        raise ClipReceiptError("FFmpeg returned an invalid sample frame") from None
    return {"width": dimensions[0], "height": dimensions[1],
            "decoded_rgb_sha256": fingerprint}


def build_clip_receipt(path, *, task_id, model, validation=None,
                       ffprobe="ffprobe", ffmpeg="ffmpeg", timeout_seconds=20):
    """Validate, hash and sample a local clip; never downloads or approves it."""
    if not isinstance(task_id, str) or not task_id.strip() or len(task_id) > 256:
        raise ClipReceiptError("task_id is invalid")
    if not isinstance(model, str) or not model.strip() or len(model) > 128:
        raise ClipReceiptError("model is invalid")
    if not isinstance(timeout_seconds, (int, float)) or not 1 <= timeout_seconds <= 60:
        raise ClipReceiptError("sample timeout is outside the allowed range")

    from astra_v2.agnes_clip_validation import probe_candidate
    metadata = validation if validation is not None else probe_candidate(
        path, ffprobe=ffprobe, timeout_seconds=timeout_seconds)
    if not isinstance(metadata, dict) or metadata.get("valid") is not True:
        raise ClipReceiptError("candidate has no successful local validation")
    if metadata.get("publication_approved") is not False:
        raise ClipReceiptError("candidate validation must remain non-approving")

    candidate = Path(metadata.get("path") or path)
    try:
        resolved = candidate.resolve(strict=True)
        before = resolved.stat()
        if not resolved.is_file() or resolved.is_symlink():
            raise ClipReceiptError("candidate is not a regular local file")
        file_hash = _sha256_file(resolved)
        after = resolved.stat()
    except ClipReceiptError:
        raise
    except (OSError, RuntimeError):
        raise ClipReceiptError("candidate file could not be fingerprinted") from None
    if (before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns
            or before.st_ino != after.st_ino):
        raise ClipReceiptError("candidate changed while its receipt was being built")
    if before.st_size != metadata.get("size_bytes"):
        raise ClipReceiptError("candidate size differs from validated metadata")

    duration = float(metadata["duration_seconds"])
    timestamps = sorted(set((0.0, round(duration / 2, 3), round(max(0.0, duration - 0.1), 3))))
    samples = []
    for index, timestamp in enumerate(timestamps):
        frame = _decoded_frame_fingerprint(
            resolved, timestamp, ffmpeg=ffmpeg, timeout_seconds=timeout_seconds)
        samples.append({"sample_index": index, "requested_timestamp_seconds": timestamp, **frame})

    return {
        "schema_version": 1,
        "provider": "agnes",
        "model": model.strip(),
        "task_id": task_id.strip(),
        "candidate": {
            "path": str(resolved),
            "size_bytes": before.st_size,
            "file_sha256": file_hash,
            "duration_seconds": duration,
            "width": metadata["width"],
            "height": metadata["height"],
            "container": metadata["container"],
            "video_codec": metadata["video_codec"],
            "audio_streams": metadata["audio_streams"],
        },
        "decoded_frame_samples": samples,
        "sample_scope": "first, midpoint and near-end decoded frames only",
        "visual_review_status": "pending",
        "publication_approved": False,
    }
