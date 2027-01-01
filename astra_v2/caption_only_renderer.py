"""Kinetic caption-only Shorts renderer: local Kokoro narration + animated captions + MP4.

Plain dark canvas, bold word-accent typography, and gentle caption-only motion.
No illustrations, stock footage, background scenes, network calls, or paid APIs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from imageio_ffmpeg import get_ffmpeg_exe

from astra_v2.caption_duration_profiles import (
    LEGACY_REVIEW, PUBLISHER_SHORT, PROFILES, validate_duration_profile,
)
from astra_v2.caption_asr_qa import run_caption_lane_asr_qa
from astra_v2.subtitle_export import write_subtitle_sidecars

WIDTH, HEIGHT, FPS, RATE = 1080, 1920, 30, 24000


def _write_concat_manifest(path: Path, segment_paths: list[Path]) -> None:
    """Write one FFmpeg concat-demuxer entry per video segment."""
    with path.open("w", encoding="utf-8") as handle:
        for segment in segment_paths:
            handle.write(f"file '{segment.as_posix()}'\n")


def _visual_subshot_durations(duration: float, max_shot_seconds: float = 1.0) -> list[float]:
    """Split each caption hold into <=1s visual cuts without changing its timing."""
    duration = float(duration)
    max_shot_seconds = float(max_shot_seconds)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Visual segment duration must be finite and positive")
    if not math.isfinite(max_shot_seconds) or max_shot_seconds <= 0:
        raise ValueError("Maximum visual shot duration must be finite and positive")
    count = max(1, math.ceil(duration / max_shot_seconds))
    shot = duration / count
    durations = [shot] * count
    durations[-1] = duration - sum(durations[:-1])
    if any(not math.isfinite(value) or value <= 0 or value > max_shot_seconds + 1e-9
           for value in durations):
        raise ValueError("Unable to construct valid visual subshot durations")
    return durations


def _allocate_visual_frame_counts(durations: list[float], total_frames: int,
                                  fps: int = FPS, max_frames: int = FPS) -> list[int]:
    """Allocate exact total output frames across subshots without per-clip truncation."""
    if (not isinstance(durations, list) or not durations
            or isinstance(total_frames, bool) or not isinstance(total_frames, int)
            or isinstance(fps, bool) or not isinstance(fps, int) or fps <= 0
            or isinstance(max_frames, bool) or not isinstance(max_frames, int)
            or max_frames <= 0 or total_frames < len(durations)):
        raise ValueError("Invalid visual frame allocation inputs")
    values = [float(value) for value in durations]
    if any(not math.isfinite(value) or value <= 0 for value in values):
        raise ValueError("Visual shot durations must be finite and positive")
    quotas = [value / sum(values) * total_frames for value in values]
    frames = [max(1, min(max_frames, math.floor(value))) for value in quotas]
    difference = total_frames - sum(frames)
    if difference > 0:
        order = sorted(range(len(frames)), key=lambda i: (quotas[i] - frames[i], -i), reverse=True)
        while difference:
            changed = False
            for index in order:
                if frames[index] < max_frames:
                    frames[index] += 1
                    difference -= 1
                    changed = True
                    if difference == 0:
                        break
            if not changed:
                raise ValueError("Unable to distribute target frames across visual shots")
    elif difference < 0:
        order = sorted(range(len(frames)), key=lambda i: (quotas[i] - frames[i], i))
        while difference:
            changed = False
            for index in order:
                if frames[index] > 1:
                    frames[index] -= 1
                    difference += 1
                    changed = True
                    if difference == 0:
                        break
            if not changed:
                raise ValueError("Unable to reduce visual shots to target frame count")
    if sum(frames) != total_frames or any(value < 1 or value > max_frames for value in frames):
        raise ValueError("Visual frame allocation failed its exact-count contract")
    return frames


def _final_assembly_command(segment_list: Path, concat_path: Path, target: Path,
                            stream_copy_video: bool = False) -> list[str]:
    """Normalize concatenated caption segments into one timestamp-stable MP4.

    Default re-encodes video (libx264 veryfast CRF23) exactly as before: the
    segments were already encoded once at CRF23, so this is a second lossy
    generation. ``stream_copy_video`` (opt-in via
    ASTRA_CAPTION_FINAL_COPY=1 at the call site) stream-copies the segment
    video instead and only re-encodes audio; +genpts and the post-assembly
    stream verification still run. It stays opt-in because the re-encode is
    also the timestamp-normalization step.
    """
    video = (["-c:v", "copy"] if stream_copy_video else
             ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
              "-r", str(FPS), "-pix_fmt", "yuv420p"])
    return [
        get_ffmpeg_exe(), "-y", "-fflags", "+genpts",
        "-f", "concat", "-safe", "0",
        "-i", str(segment_list), "-i", str(concat_path),
        "-map", "0:v:0", "-map", "1:a:0",
        *video,
        "-af", "highpass=f=75,acompressor=threshold=0.12:ratio=2.2:attack=8:release=110,loudnorm=I=-14:TP=-1.5:LRA=7,alimiter=limit=0.89,aresample=48000",
        "-c:a", "aac", "-b:a", "384k", "-ar", "48000", "-ac", "2", "-shortest",
        "-movflags", "+faststart", str(target),
    ]


def _caption_fits_two_lines(words: list[str], max_width: int = 900,
                              font_size: int = 36) -> bool:
    """Mirror the floating-caption renderer's narrowest permitted text layout."""
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    font = _font(font_size)
    lines, current = [], ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if probe.textbbox((0, 0), candidate, font=font)[2] > max_width and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return len(lines) <= 2


def caption_chunks(text: str, max_words: int = 5) -> list[str]:
    """Split narration into compact cards that fit the renderer's two-line limit."""
    if isinstance(max_words, bool) or not isinstance(max_words, int) or max_words < 1:
        raise ValueError("Maximum caption words must be a positive integer")
    words = re.findall(r"\S+", str(text).strip())
    sentences, current = [], []
    for word in words:
        current.append(word)
        if re.search(r"[.!?][\"')\]]*$", word):
            sentences.append(current)
            current = []
    if current:
        sentences.append(current)

    chunks = []
    for sentence in sentences:
        count = len(sentence)
        group_count = max(1, math.ceil(count / max_words))
        base, extra = divmod(count, group_count)
        sizes = [base + 1] * extra + [base] * (group_count - extra)
        offset = 0
        for size in sizes:
            group = sentence[offset:offset + size]
            offset += size
            # Preserve sentence order and balanced grouping, but split any
            # card that would exceed two lines at the minimum readable size.
            pending = [group]
            while pending:
                part = pending.pop(0)
                if len(part) > 1 and not _caption_fits_two_lines(part):
                    midpoint = len(part) // 2
                    pending[0:0] = [part[:midpoint], part[midpoint:]]
                else:
                    chunks.append(" ".join(part))
    return [chunk for chunk in chunks if chunk]

def _caption_durations(chunks: list[str], audio_duration: float) -> list[float]:
    """Estimate caption windows over one uninterrupted narration performance."""
    if not chunks or audio_duration <= 0:
        return []
    weights = []
    for chunk in chunks:
        spoken = re.sub(r"[^\w']", "", chunk)
        punctuation = len(re.findall(r"[,;:—–.!?]", chunk))
        weights.append(max(1, len(spoken)) + punctuation * 2.5)
    total = sum(weights)
    durations = [audio_duration * weight / total for weight in weights]
    durations[-1] = max(0.01, audio_duration - sum(durations[:-1]))
    return durations


def phrase_pause_seconds(phrase: str) -> float:
    """Use punctuation to create natural, varied spoken-story pauses."""
    value = str(phrase).rstrip()
    while value.endswith(('"', "'", ')', ']', '}')):
        value = value[:-1]
    if value.endswith((".", "!", "?")):
        return 0.48
    if value.endswith(("—", "–")):
        return 0.30
    if value.endswith((",", ";", ":")):
        return 0.25
    # A visible, consistent breath between caption cards, even mid-sentence.
    return 0.18

def _caption_sound_effects(duration: float, boundaries: list[float], sample_rate: int = RATE) -> np.ndarray:
    """Create subtle, locally synthesized transition whooshes and reveal impacts."""
    # Round back to the nearest sample so effects align with narration.
    sample_count = max(1, int(round(float(duration) * sample_rate)))
    track = np.zeros(sample_count, dtype=np.float32)
    for index, start in enumerate(boundaries):
        if index % 2 and index != len(boundaries) - 1:
            continue
        offset = max(0, int(start * sample_rate))
        length = min(int(0.18 * sample_rate), len(track) - offset)
        if length <= 0:
            continue
        t = np.arange(length, dtype=np.float32) / sample_rate
        envelope = np.maximum(np.sin(np.linspace(0, np.pi, length, dtype=np.float32)), 0.0) ** 1.5
        # A restrained descending sweep plus filtered-noise texture.
        sweep = np.sin(2 * np.pi * (620 - 360 * t / 0.18) * t)
        noise = np.random.default_rng(index + 17).normal(0, 1, length).astype(np.float32)
        effect = (0.72 * sweep + 0.28 * noise) * envelope * 0.028
        track[offset:offset + length] += effect
    return track


def _fit_speed_to_duration(speed: float, duration_seconds: float,
                              target_seconds: float | None = None,
                              duration_profile: str = LEGACY_REVIEW) -> float:
    """Estimate a bounded speed correction using the selected duration profile."""
    if duration_profile not in PROFILES:
        raise ValueError("Unsupported caption duration profile")
    minimum, maximum, include_minimum, include_maximum = PROFILES[duration_profile]
    if duration_seconds <= 0:
        raise ValueError("Audio duration must be positive")
    lower_ok = duration_seconds >= minimum if include_minimum else duration_seconds > minimum
    upper_ok = True if maximum is None else (duration_seconds <= maximum if include_maximum else duration_seconds < maximum)
    if lower_ok and upper_ok:
        return float(speed)
    target = target_seconds or (55.0 if duration_profile == PUBLISHER_SHORT else 34.0)
    if target <= 0:
        raise ValueError("Target duration must be positive")
    return max(0.65, min(2.0, float(speed) * duration_seconds / target))


def _font(size: int, family: str = "sans"):
    families = {
        "sans": ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf", "/usr/share/fonts/truetype/lato/Lato-Heavy.ttf"),
        "serif": ("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", "/usr/share/fonts/truetype/liberation2/LiberationSerif-Bold.ttf"),
        "mono": ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", "/usr/share/fonts/truetype/liberation2/LiberationMono-Bold.ttf"),
    }
    for candidate in families.get(family, families["sans"]):
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def _caption_emphasis_index(words: list[str]) -> int:
    """Choose a meaningful word deterministically, without an external model."""
    ignored = {"a","an","and","are","as","at","but","by","for","from","he","her",
               "his","i","in","is","it","its","of","on","or","our","she","the",
               "their","there","they","this","to","was","we","were","what","when",
               "where","who","why","with","you","your"}
    candidates = [(i, re.sub(r"[^A-Za-z0-9']", "", word).lower())
                  for i, word in enumerate(words)]
    meaningful = [(i, word) for i, word in candidates
                  if word and word not in ignored and len(word) > 2]
    return meaningful[-1][0] if meaningful else max(0, len(words) - 1)


def _caption_frame(text: str, output: Path, index: int, style: str = "kinetic"):
    """Draw cinematic gradient artwork with a high-contrast animated-caption plate."""
    if style not in {"control", "kinetic", "cinematic", "editorial", "neon", "paper", "varied"}:
        raise ValueError("Unsupported caption style")
    if style == "varied":
        style = ("kinetic", "editorial", "neon", "paper", "cinematic")[index % 5]
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH]
    yv, xv = yy / max(1, HEIGHT - 1), xx / max(1, WIDTH - 1)
    palettes = {
        "control": ((5, 9, 22), (14, 18, 36), (9, 34, 48), (20, 8, 35)),
        "kinetic": ((5, 9, 22), (14, 18, 36), (9, 34, 48), (20, 8, 35)),
        "cinematic": ((8, 7, 24), (35, 19, 55), (50, 20, 75), (12, 45, 72)),
        "editorial": ((27, 18, 12), (48, 32, 22), (88, 49, 24), (35, 55, 62)),
        "neon": ((5, 5, 18), (20, 20, 28), (0, 78, 95), (85, 12, 90)),
        "paper": ((190, 178, 150), (224, 214, 190), (40, 28, 12), (15, 45, 38)),
    }
    start, middle, glow_a_rgb, glow_b_rgb = palettes[style]
    base = np.zeros((HEIGHT, WIDTH, 3), dtype=np.float32)
    for channel in range(3):
        base[:, :, channel] = start[channel] + (middle[channel] - start[channel]) * yv
    glow_a = np.exp(-(((xv - 0.16) / 0.48) ** 2 + ((yv - 0.20) / 0.28) ** 2) * 2.0)
    glow_b = np.exp(-(((xv - 0.88) / 0.42) ** 2 + ((yv - 0.82) / 0.30) ** 2) * 2.0)
    for channel in range(3):
        base[:, :, channel] += glow_a_rgb[channel] * glow_a + glow_b_rgb[channel] * glow_b
    image = Image.fromarray(np.uint8(np.clip(base, 0, 255)), "RGB")
    draw = ImageDraw.Draw(image, "RGBA")
    frame_color = {"editorial": (244, 202, 142, 85), "neon": (70, 245, 235, 150),
                   "paper": (230, 210, 160, 120), "cinematic": (170, 135, 230, 90)}.get(style, (104, 205, 226, 42))
    draw.rounded_rectangle((54, 300, WIDTH - 54, HEIGHT - 300), radius=54,
                           outline=frame_color, width=3)
    draw.rounded_rectangle((78, 332, WIDTH - 78, HEIGHT - 332), radius=42,
                           outline=(255, 255, 255, 16), width=2)
    words = str(text).split()
    font_size = {
        "cinematic": 112 if len(words) <= 4 else 94,
        "editorial": 100 if len(words) <= 4 else 86,
        "neon": 104 if len(words) <= 4 else 88,
        "paper": 96 if len(words) <= 4 else 82,
    }.get(style, 94 if len(words) <= 4 else 82)
    font_family = {"editorial": "serif", "paper": "serif", "neon": "mono"}.get(style, "sans")
    font = _font(font_size, font_family)
    lines, current = [], []
    for word in words:
        candidate = " ".join(current + [word])
        if draw.textbbox((0, 0), candidate, font=font)[2] > 900 and current:
            lines.append(current)
            current = [word]
        else:
            current.append(word)
    if current:
        lines.append(current)
    while len(lines) > 3 and font_size > 54:
        font_size -= 4
        font = _font(font_size, font_family)
        lines, current = [], []
        for word in words:
            candidate = " ".join(current + [word])
            if draw.textbbox((0, 0), candidate, font=font)[2] > 900 and current:
                lines.append(current)
                current = [word]
            else:
                current.append(word)
        if current:
            lines.append(current)
    if len(lines) > 3:
        raise ValueError("Caption exceeds the safe three-line display limit")
    accent_index = _caption_emphasis_index(words) if style != "control" else max(0, len(words) - 1)
    line_height = font_size + (44 if style == "cinematic" else 36)
    y = int(HEIGHT * (0.40 if style == "cinematic" else 0.46)) - (len(lines) * line_height) // 2
    word_index = 0
    for line_words in lines:
        widths = [draw.textbbox((0, 0), w, font=font)[2] for w in line_words]
        space = draw.textbbox((0, 0), " ", font=font)[2]
        line_width = sum(widths) + space * max(0, len(line_words) - 1)
        x = (WIDTH - line_width) // 2
        for word, width in zip(line_words, widths):
            if word_index == accent_index:
                color = {"neon": (90, 255, 235, 255), "paper": (255, 205, 115, 255)}.get(style, (255, 190, 105, 255))
            elif word_index % 3 == 1 and style != "control":
                color = {"neon": (245, 100, 255, 255), "paper": (195, 220, 160, 255), "editorial": (135, 220, 225, 255)}.get(style, (117, 229, 226, 255))
            else:
                color = (42, 34, 24, 255) if style == "paper" else (248, 250, 255, 255)
            draw.text((x + 4, y + 7), word, font=font, fill=(0, 0, 0, 210),
                      stroke_width=7, stroke_fill=(0, 0, 0, 170))
            draw.text((x, y), word, font=font, fill=color,
                      stroke_width=1, stroke_fill=(7, 15, 30, 255))
            x += width + space
            word_index += 1
        y += line_height
    image.save(output, "PNG", optimize=True)


def _cinematic_scene_frame(text: str, output: Path, index: int,
                           caption_index: int | None = None,
                           visual_context: str | None = None,
                           visual_asset_namespace: str = "") -> str:
    """Compose a scene-context plate with a stable-position floating caption."""
    from astra_v2.cinematic_caption_visuals import (
        create_floating_caption, create_scene_plate,
    )

    plate = output.with_name(f"{output.stem}-scene.png")
    overlay = output.with_name(f"{output.stem}-caption.png")
    create_scene_plate(visual_context or text, plate, index=index,
                       asset_namespace=visual_asset_namespace)
    create_floating_caption(
        text, overlay, index=index if caption_index is None else caption_index
    )
    with Image.open(plate) as background, Image.open(overlay) as caption:
        composed = Image.alpha_composite(
            background.convert("RGBA"), caption.convert("RGBA")
        ).convert("RGB")
        composed.save(output, "PNG", optimize=True)
    asset_fingerprint = hashlib.sha256(output.read_bytes()).hexdigest()
    return asset_fingerprint


def _verify_mp4_streams(target: Path) -> None:
    """Decode both required streams; fail if the muxed file lacks audio or video."""
    ffmpeg = get_ffmpeg_exe()
    subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(target),
         "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"],
        check=True, capture_output=True, text=True,
    )


def render_caption_video(narration: str, output: str, voice: str = "af_heart",
                         speed: float = 0.95, fps: int = FPS,
                         duration_profile: str = LEGACY_REVIEW,
                         caption_style: str = "varied",
                         scene_narrations: list[dict] | None = None,
                         visual_asset_namespace: str | None = None) -> dict:
    """Synthesize continuous narration, estimate caption windows, and mux MP4."""
    narration = " ".join(str(narration).split())
    if not narration:
        raise ValueError("Narration is required")
    if not np.isfinite(float(speed)) or not 0.5 <= float(speed) <= 2.0:
        raise ValueError("Voice speed must be finite and between 0.5 and 2.0")
    if int(fps) != FPS:
        raise ValueError("Only 30 fps output is supported")
    if caption_style not in {"control", "kinetic", "cinematic", "editorial", "neon", "paper", "varied"}:
        raise ValueError("Unsupported caption style")
    # Import lazily so text-only validation/tests do not download or initialize models.
    render_started = time.monotonic()
    print("ASTRA_RENDER_STAGE=voice_engine_init", flush=True)
    from studio_renderer import voice_engine
    engine = voice_engine()
    print(f"ASTRA_RENDER_STAGE=voice_engine_ready elapsed={time.monotonic()-render_started:.2f}s", flush=True)
    if scene_narrations is not None and not str(visual_asset_namespace or "").strip():
        raise ValueError("A unique visual asset namespace is required for every story Short")
    if scene_narrations is None:
        caption_rows = [
            {"caption": chunk, "scene_index": None, "scene_id": None}
            for chunk in caption_chunks(narration)
        ]
    else:
        if not isinstance(scene_narrations, list) or not scene_narrations:
            raise ValueError("Scene narration mapping must be a non-empty list")
        caption_rows = []
        source_parts = []
        seen_scene_ids = set()
        for scene in scene_narrations:
            if not isinstance(scene, dict):
                raise ValueError("Scene narration mapping rows must be objects")
            scene_index = scene.get("scene_index")
            scene_id = scene.get("scene_id")
            scene_text = " ".join(str(scene.get("text") or "").split())
            if (type(scene_index) is not int or scene_index < 1
                    or not isinstance(scene_id, str) or not scene_id.strip()
                    or scene_id in seen_scene_ids or not scene_text):
                raise ValueError("Scene narration mapping contains invalid or duplicate identity")
            seen_scene_ids.add(scene_id)
            source_parts.append(scene_text)
            caption_rows.extend(
                {"caption": chunk, "scene_index": scene_index, "scene_id": scene_id}
                for chunk in caption_chunks(scene_text)
            )
        if " ".join(source_parts).split() != narration.split():
            raise ValueError("Scene narration mapping does not exactly cover narration in order")
    chunks = [row["caption"] for row in caption_rows]
    # Keep one visual language throughout a Short; rotate palettes between videos,
    # not between every caption card. This makes the reading rhythm predictable.
    style_cycle = ("kinetic", "editorial", "neon", "paper", "cinematic")
    resolved_caption_style = (style_cycle[sum(ord(char) for char in narration) % len(style_cycle)]
                              if caption_style == "varied" else caption_style)
    target = Path(output).expanduser()
    if target.suffix.lower() != ".mp4":
        raise ValueError("Output filename must end in .mp4")
    target.parent.mkdir(parents=True, exist_ok=True)

    if duration_profile not in PROFILES:
        raise ValueError("Unsupported caption duration profile")

    def synthesize_at(requested_speed: float):
        # Spoken-form text for TTS only; caption wording stays original.
        from astra_v2.audio_mix import (
            compress_silence, normalize_speech_rms, trim_silence)
        from astra_v2.narration_text import prepare_for_tts
        samples, sample_rate = engine.create(
            prepare_for_tts(str(narration).strip()),
            voice=voice, speed=float(requested_speed), lang="en-us"
        )
        samples = np.asarray(samples, dtype=np.float32)
        if sample_rate != RATE or not len(samples) or not np.isfinite(samples).all():
            raise RuntimeError("Kokoro returned invalid continuous narration audio")
        # No dead air, consistent perceived level (RMS, not peak).
        samples = compress_silence(trim_silence(samples, RATE), RATE)
        return normalize_speech_rms(samples)

    audio_started = time.monotonic()
    print("ASTRA_RENDER_STAGE=kokoro_synthesis_start", flush=True)
    continuous_audio = synthesize_at(float(speed))
    print(f"ASTRA_RENDER_STAGE=kokoro_synthesis_done elapsed={time.monotonic()-audio_started:.2f}s", flush=True)
    audio_duration = len(continuous_audio) / RATE
    durations = _caption_durations(chunks, audio_duration)
    pauses = [0.0] * max(0, len(chunks) - 1)
    actual_duration = audio_duration
    duration_check = validate_duration_profile(
        {"caption_duration_profile": duration_profile}, actual_duration
    )
    if not duration_check["within_profile"]:
        adjusted_speed = _fit_speed_to_duration(float(speed), actual_duration,
                                                duration_profile=duration_profile)
        if abs(adjusted_speed - float(speed)) >= 0.01:
            continuous_audio = synthesize_at(adjusted_speed)
            audio_duration = len(continuous_audio) / RATE
            durations = _caption_durations(chunks, audio_duration)
            speed = adjusted_speed
            actual_duration = audio_duration
            duration_check = validate_duration_profile(
                {"caption_duration_profile": duration_profile}, actual_duration
            )

    with tempfile.TemporaryDirectory(prefix="astra-caption-") as temp:
        work = Path(temp)
        concat_path = work / "audio.wav"
        # Preserve the entire narration as one uninterrupted TTS performance.
        pcm = continuous_audio.copy()
        boundaries = []
        elapsed = 0.0
        for index, duration in enumerate(durations):
            elapsed += duration
            if index < len(pauses):
                elapsed += pauses[index]
                boundaries.append(elapsed)
        pcm = pcm + _caption_sound_effects(len(pcm) / RATE, boundaries)
        with wave.open(str(concat_path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(RATE)
            handle.writeframes((np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes())

        scene_visual_contexts = {
            scene["scene_id"]: scene["text"] for scene in (scene_narrations or [])
        }
        manifest = []
        cursor = 0.0
        segment_list = work / "video-segments.txt"
        segment_paths = []
        visual_shots = []
        visual_asset_fingerprints = []
        print(f"ASTRA_RENDER_STAGE=visual_encode_start captions={len(chunks)}", flush=True)
        all_visual_durations = []
        caption_visual_ranges = []
        for duration in durations:
            start_index = len(all_visual_durations)
            all_visual_durations.extend(_visual_subshot_durations(duration))
            caption_visual_ranges.append((start_index, len(all_visual_durations)))
        total_video_frames = max(len(all_visual_durations), int(round(audio_duration * FPS)))
        allocated_frame_counts = _allocate_visual_frame_counts(
            all_visual_durations, total_video_frames, fps=FPS, max_frames=FPS
        )
        for index, (phrase, duration) in enumerate(zip(chunks, durations)):
            pause = pauses[index] if index < len(pauses) else 0.0
            range_start, range_end = caption_visual_ranges[index]
            shot_frame_counts = allocated_frame_counts[range_start:range_end]
            shot_durations = [frames / FPS for frames in shot_frame_counts]
            segment_duration = sum(shot_durations) + pause
            row = caption_rows[index]
            manifest.append({"caption": phrase, "start": round(cursor, 3),
                             "end": round(cursor + sum(shot_durations), 3),
                             "visual": "unique_procedural_scene_plate_with_floating_caption",
                             "caption_style": resolved_caption_style,
                             "scene_index": row["scene_index"],
                             "scene_id": row["scene_id"]})
            zoom_limit = {"control": "1.03", "kinetic": "1.06", "cinematic": "1.09",
                          "editorial": "1.05", "neon": "1.07", "paper": "1.04"}[resolved_caption_style]
            zoom_step = "0.0005" if resolved_caption_style in {"control", "paper"} else "0.0008"
            fade_duration = 0.24 if resolved_caption_style in {"cinematic", "editorial"} else 0.14
            visual_cursor = cursor
            for sub_index, (shot_duration, shot_frame_count) in enumerate(
                    zip(shot_durations, shot_frame_counts)):
                visual_index = index * 100 + sub_index
                frame = work / f"caption-frame-{index:04d}-{sub_index:02d}.png"
                segment = work / f"segment-{index:04d}-{sub_index:02d}.mp4"
                shot_started = time.monotonic()
                asset_fingerprint = _cinematic_scene_frame(
                    phrase, frame, visual_index, caption_index=index,
                    visual_context=scene_visual_contexts.get(row["scene_id"], phrase),
                    visual_asset_namespace=str(visual_asset_namespace or "legacy-review"),
                )
                visual_asset_fingerprints.append(asset_fingerprint)
                visual_shots.append({
                    "visual_index": visual_index,
                    "caption_index": index,
                    "scene_index": row["scene_index"],
                    "scene_id": row["scene_id"],
                    "start": round(visual_cursor, 3),
                    "end": round(visual_cursor + shot_duration, 3),
                })
                filters = [
                    f"zoompan=z='min(zoom+{zoom_step},{zoom_limit})':"
                    "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                    f"d=1:s=1080x1920:fps=30"
                ]
                # Fade only at caption boundaries; internal visual cuts stay crisp.
                if sub_index == 0:
                    fade_in = min(fade_duration, shot_duration / 4)
                    filters.append(f"fade=t=in:st=0:d={fade_in:.3f}")
                if sub_index == len(shot_durations) - 1:
                    fade_out = min(0.10, shot_duration / 4)
                    fade_out_start = max(0.0, shot_duration - fade_out)
                    filters.append(
                        f"fade=t=out:st={fade_out_start:.3f}:d={fade_out:.3f}"
                    )
                filters.append("format=yuv420p")
                segment_command = [
                    get_ffmpeg_exe(), "-y",
                    "-loop", "1", "-framerate", str(FPS), "-i", str(frame),
                    "-frames:v", str(shot_frame_count), "-an",
                    "-vf", ",".join(filters),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-r", str(FPS), "-pix_fmt", "yuv420p", str(segment),
                ]
                subprocess.run(segment_command, check=True, capture_output=True, text=True, timeout=60)
                print(f"ASTRA_RENDER_SHOT={len(segment_paths)+1} caption={index+1}/{len(chunks)} subshot={sub_index+1}/{len(shot_durations)} elapsed={time.monotonic()-shot_started:.2f}s", flush=True)
                if not segment.is_file() or segment.stat().st_size < 1024:
                    raise RuntimeError(
                        f"FFmpeg did not produce visual subshot {index}:{sub_index}"
                    )
                segment_paths.append(segment)
                visual_cursor += shot_duration
            cursor += segment_duration

        _write_concat_manifest(segment_list, segment_paths)
        import os
        command = _final_assembly_command(
            segment_list, concat_path, target,
            stream_copy_video=os.environ.get("ASTRA_CAPTION_FINAL_COPY", "0") == "1")
        ffmpeg = get_ffmpeg_exe()
        print(f"ASTRA_RENDER_STAGE=final_mux_start segments={len(segment_paths)}", flush=True)
        mux_started = time.monotonic()
        subprocess.run(command, check=True, capture_output=True, text=True, timeout=120)
        print(f"ASTRA_RENDER_STAGE=final_mux_done elapsed={time.monotonic()-mux_started:.2f}s", flush=True)
        if not target.is_file() or target.stat().st_size < 1024:
            raise RuntimeError("FFmpeg did not produce a valid MP4 file")
        # Require both streams to decode before marking the MP4 ready for review.
        print("ASTRA_RENDER_STAGE=stream_validation_start", flush=True)
        _verify_mp4_streams(target)
        print(f"ASTRA_RENDER_STAGE=complete elapsed={time.monotonic()-render_started:.2f}s", flush=True)
        captioned_words = sum(len(row["caption"].split()) for row in manifest)
        scene_coverage = []
        if scene_narrations is not None:
            for scene in scene_narrations:
                scene_rows = [row for row in manifest
                              if row["scene_index"] == scene["scene_index"]
                              and row["scene_id"] == scene["scene_id"]]
                expected_words = len(scene["text"].split())
                covered_words = sum(len(row["caption"].split()) for row in scene_rows)
                scene_coverage.append({
                    "scene_index": scene["scene_index"], "scene_id": scene["scene_id"],
                    "expected_words": expected_words, "captioned_words": covered_words,
                    "coverage_complete": bool(scene_rows) and covered_words == expected_words,
                })
        scene_coverage_complete = (
            scene_narrations is not None and bool(scene_coverage)
            and all(row["coverage_complete"] for row in scene_coverage)
        )
        sidecar = {
            "schema_version": 2 if scene_narrations is not None else 1, "fps": FPS,
            "caption_duration_profile": duration_profile,
            "narration_pause_profile": "continuous_single_pass",
            "caption_timing_method": "character_weighted_estimate_not_forced_alignment",
            "duration_profile_within_range": duration_check["within_profile"],
            "duration_seconds": round(cursor, 3), "captions": manifest,
            "burned_in": True,
            "overlay_method": "locally_generated_scene_plate_with_transparent_floating_caption_and_animated_camera_zoom",
            "caption_style": resolved_caption_style,
            "audio_loudness_target_lufs": -14,
            "audio_mastering": "highpass_compression_loudness_normalization_limiter",
            "sound_effect_profile": "subtle_synthesized_transition_whoosh_v1",
            "caption_coverage_complete": bool(manifest) and captioned_words == len(narration.split()),
            "captioned_words": captioned_words,
            "scene_caption_coverage_complete": scene_coverage_complete,
            "scene_caption_coverage": scene_coverage,
            "visual_shot_count": len(visual_shots),
            "visual_shots": visual_shots,
            "visual_asset_namespace": str(visual_asset_namespace or ""),
            "visual_asset_fingerprints": visual_asset_fingerprints,
            "max_visual_shot_duration_seconds": max(
                (row["end"] - row["start"] for row in visual_shots), default=0.0
            ),
        }
        # Portable subtitle sidecars from the same manifest timing; the
        # burned-in captions and timing method are unchanged.
        subtitles = write_subtitle_sidecars(manifest, target)
        sidecar["subtitle_srt"] = Path(subtitles["srt"]).name
        sidecar["subtitle_vtt"] = Path(subtitles["vtt"]).name
        sidecar["subtitle_readability_warnings"] = subtitles["readability_warnings"]
        # Report-only manifest-vs-ASR drift QA over the narration WAV and
        # caption manifest that coexist here. Cheap "unavailable" report
        # unless ASTRA_CAPTION_ASR_QA=1 (see astra_v2/caption_asr_qa.py);
        # it never blocks the render or grants publisher eligibility.
        sidecar["caption_asr_qa"] = run_caption_lane_asr_qa(
            concat_path, manifest)
        (target.with_suffix(".captions.json")).write_text(
            json.dumps(sidecar, indent=2), encoding="utf-8")
    return {"output": str(target), "duration_seconds": round(cursor, 3),
            "subtitle_srt": sidecar["subtitle_srt"],
            "subtitle_vtt": sidecar["subtitle_vtt"],
            "duration_profile_within_range": duration_check["within_profile"],
            "caption_count": len(chunks), "resolution": "1080x1920",
            "voice": voice, "speed": round(float(speed), 3),
            "caption_style": resolved_caption_style, "caption_duration_profile": duration_profile,
            "burned_in_captions": True, "caption_coverage_complete": sidecar["caption_coverage_complete"],
            "scene_caption_coverage_complete": sidecar["scene_caption_coverage_complete"],
            "scene_count": len(sidecar["scene_caption_coverage"]),
            "visual_shot_count": sidecar["visual_shot_count"],
            "visual_asset_count": len(sidecar["visual_asset_fingerprints"]),
            "max_visual_shot_duration_seconds": sidecar["max_visual_shot_duration_seconds"],
            "caption_asr_qa_status": sidecar["caption_asr_qa"]["status"],
            "quality_check": "passed", "published": False}


def main():
    parser = argparse.ArgumentParser(description="Render narration + captions only")
    parser.add_argument("--script", required=True, help="Text narration")
    parser.add_argument("--output", required=True, help="Destination .mp4")
    parser.add_argument("--voice", default="af_heart")
    parser.add_argument("--speed", type=float, default=0.95)
    parser.add_argument("--duration-profile", choices=sorted(PROFILES), default=LEGACY_REVIEW)
    parser.add_argument("--caption-style", choices=("control", "kinetic", "cinematic", "editorial", "neon", "paper", "varied"),
                        default="varied")
    args = parser.parse_args()
    print(json.dumps(render_caption_video(args.script, args.output, args.voice, args.speed,
                                         duration_profile=args.duration_profile,
                                         caption_style=args.caption_style), indent=2))


if __name__ == "__main__":
    main()
