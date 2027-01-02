"""Opt-in Agnes video clip client for isolated ASTRA evaluation.

This adapter intentionally does not join scheduled generation or publishing.
"""
import ipaddress
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request


API_BASE = "https://apihub.agnes-ai.com"
VIDEO_MODEL = "agnes-video-v2.0"
DURATION_FRAMES = {5: 121, 10: 241}
DEFAULT_WIDTH = 768
DEFAULT_HEIGHT = 1152


def enabled():
    """Require explicit opt-in and an explicit free-tier confirmation."""
    return (
        os.getenv("ASTRA_AGNES_VIDEO_ENABLED") == "1"
        and os.getenv("ASTRA_AGNES_FREE_CONFIRMED") == "1"
        and bool(os.getenv("AGNES_API_KEY", "").strip())
    )


def _api_key():
    if not enabled():
        raise RuntimeError(
            "Agnes disabled: set ASTRA_AGNES_VIDEO_ENABLED=1, "
            "ASTRA_AGNES_FREE_CONFIRMED=1 and AGNES_API_KEY"
        )
    return os.environ["AGNES_API_KEY"].strip()


def _request_json(url, *, method="GET", payload=None, timeout=30):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={
            "Authorization": "Bearer " + _api_key(),
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(2 * 1024 * 1024)
        result = json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Never include request headers or credentials in surfaced errors.
        raise RuntimeError("Agnes API HTTP " + str(exc.code)) from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError("Agnes API transport error: " + type(exc).__name__) from None
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Agnes API returned invalid JSON") from None
    if not isinstance(result, dict):
        raise RuntimeError("Agnes API returned an invalid response")
    return result


def submit_clip(prompt, *, duration=5, width=DEFAULT_WIDTH, height=DEFAULT_HEIGHT,
                seed=None, negative_prompt=None):
    """Submit one short text-to-video candidate; no image upload or auto fallback."""
    if not isinstance(prompt, str) or not 20 <= len(prompt.strip()) <= 2000:
        raise ValueError("prompt must contain 20–2000 characters")
    if duration not in DURATION_FRAMES:
        raise ValueError("duration must be 5 or 10 seconds")
    if (type(width) is not int or type(height) is not int
            or width < 256 or height < 256 or width * height > 1280 * 720):
        raise ValueError("requested dimensions exceed the supported evaluation bound")
    payload = {
        "model": VIDEO_MODEL,
        "prompt": prompt.strip(),
        "width": width,
        "height": height,
        "num_frames": DURATION_FRAMES[duration],
        "frame_rate": 24,
    }
    if seed is not None:
        if type(seed) is not int or not 0 <= seed <= 2**31 - 1:
            raise ValueError("seed must be a non-negative 32-bit integer")
        payload["seed"] = seed
    if negative_prompt:
        if not isinstance(negative_prompt, str) or len(negative_prompt) > 1000:
            raise ValueError("negative_prompt must be at most 1000 characters")
        payload["negative_prompt"] = negative_prompt
    result = _request_json(API_BASE + "/v1/videos", method="POST", payload=payload, timeout=60)
    task_id = result.get("video_id") or result.get("task_id") or result.get("id")
    if not isinstance(task_id, str) or not task_id.strip():
        raise RuntimeError("Agnes API response did not contain a task identifier")
    return {"task_id": task_id, "model": VIDEO_MODEL, "duration_seconds": duration,
            "width": width, "height": height, "status": "submitted"}


def _validated_public_video_url(value):
    """Accept only public HTTPS URLs suitable for a later, separately guarded fetch."""
    if not isinstance(value, str) or len(value) > 4096:
        raise RuntimeError("Agnes returned an invalid video URL")
    try:
        parsed = urllib.parse.urlsplit(value)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        raise RuntimeError("Agnes returned an invalid video URL") from None
    if (parsed.scheme != "https" or not hostname or parsed.username is not None
            or parsed.password is not None or port not in (None, 443)
            or parsed.fragment or any(ord(char) < 33 for char in value)):
        raise RuntimeError("Agnes returned an invalid video URL")
    host = hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or "." not in host:
        raise RuntimeError("Agnes returned a non-public video URL")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise RuntimeError("Agnes returned a non-public video URL")
    return value


def wait_for_clip(task_id, *, poll_interval=30, timeout_seconds=1800, sleep=time.sleep,
                  monotonic=time.monotonic, cancel_check=None):
    """Poll one submitted task and return its remote URL; caller validates/downloads it."""
    if not isinstance(task_id, str) or not task_id.strip() or len(task_id) > 256:
        raise ValueError("invalid task identifier")
    if not 1 <= poll_interval <= 120 or not 1 <= timeout_seconds <= 3600:
        raise ValueError("polling bounds are invalid")
    started = monotonic()
    endpoint = API_BASE + "/agnesapi?video_id=" + urllib.parse.quote(task_id, safe="")
    while monotonic() - started <= timeout_seconds:
        if cancel_check is not None and cancel_check():
            raise RuntimeError("Agnes video generation cancelled")
        result = _request_json(endpoint, timeout=30)
        status = str(result.get("status", "")).lower()
        if status == "completed":
            data = result.get("data") if isinstance(result.get("data"), dict) else {}
            video_url = (result.get("remixed_from_video_id") or result.get("video_url")
                         or result.get("url") or data.get("video_url") or data.get("url"))
            if not isinstance(video_url, str):
                raise RuntimeError("Agnes completed task did not contain a video URL")
            video_url = _validated_public_video_url(video_url)
            return {"task_id": task_id, "status": "completed", "video_url": video_url}
        if status == "failed":
            raise RuntimeError("Agnes video generation failed")
        sleep(poll_interval)
    raise TimeoutError("Agnes video generation polling timed out")
