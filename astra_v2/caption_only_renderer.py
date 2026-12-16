"""Kinetic caption-only Shorts renderer: local Kokoro narration + animated captions + MP4.

Plain dark canvas, bold word-accent typography, and gentle caption-only motion.
No illustrations, stock footage, background scenes, network calls, or paid APIs.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from imageio_ffmpeg import get_ffmpeg_exe

from astra_v2.caption_duration_profiles import (
    LEGACY_REVIEW, PUBLISHER_SHORT, PROFILES, validate_duration_profile,
)

WIDTH, HEIGHT, FPS, RATE = 1080, 1920, 30, 24000


def _write_concat_manifest(path: Path, segment_paths: list[Path]) -> None:
    """Write one FFmpeg concat-demuxer entry per video segment."""
    with path.open("w", encoding="utf-8") as handle:
        for segment in segment_paths:
            handle.write(f"file '{segment.as_posix()}'\n")


def caption_chunks(text: str, max_words: int = 3) -> list[str]:
    """Split narration into readable punctuation-aware caption phrases."""
    words = re.findall(r"\S+", str(text).strip())
    chunks, current = [], []
    for word in words:
        current.append(word)
        terminal = bool(re.search(r"[.!?][\"')\]]*$", word))
        pause_point = bool(re.search(r"[,;:—–][\"')\]]*$", word))
        if len(current) >= max_words or (terminal and len(current) >= 3) or (pause_point and len(current) >= 4):
            chunks.append(" ".join(current))
            current = []
    if current:
        chunks.append(" ".join(current))
    return chunks


def phrase_pause_seconds(phrase: str) -> float:
    """Use punctuation to create natural, varied spoken-story pauses."""
    value = str(phrase).rstrip()
    while value.endswith(('"', "'", ')', ']', '}')):
        value = value[:-1]
    if value.endswith((".", "!", "?")):
        return 0.26
    if value.endswith(("—", "–")):
        return 0.18
    if value.endswith((",", ";", ":")):
        return 0.12
    return 0.05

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
    # Fit both line count and the widest individual word/line. A single long
    # word must not bypass wrapping and render beyond the 1080px frame.
    while (len(lines) > 3 or max(draw.textbbox((0, 0), " ".join(line), font=font)[2] for line in lines) > 900) and font_size > 48:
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
    if len(lines) > 3 or max(draw.textbbox((0, 0), " ".join(line), font=font)[2] for line in lines) > 900:
        raise ValueError("Caption exceeds the safe three-line / width display limit")
    accent_index = _caption_emphasis_index(words) if style != "control" else max(0, len(words) - 1)
    line_height = font_size + (44 if style == "cinematic" else 36)
    y = int(HEIGHT * (0.40 if style == "cinematic" else 0.46)) - (len(lines) * line_height) // 2
    # Put a stable, high-contrast plate behind every caption. This remains legible
    # across bright/dark palettes and protects long phrases from busy gradients.
    line_widths = [draw.textbbox((0, 0), " ".join(line), font=font)[2] for line in lines]
    plate_left = max(48, (WIDTH - max(line_widths)) // 2 - 34)
    plate_right = min(WIDTH - 48, (WIDTH + max(line_widths)) // 2 + 34)
    plate_top = max(250, y - 24)
    plate_bottom = min(HEIGHT - 250, y + len(lines) * line_height - 8)
    plate = Image.new("RGBA", image.size, (0, 0, 0, 0))
    plate_draw = ImageDraw.Draw(plate, "RGBA")
    if style == "paper":
        # Paper is intentionally the light-card variant: dark ink on a warm
        # opaque surface, never dark text on the dark universal caption plate.
        plate_fill, plate_outline = (248, 239, 216, 246), (75, 62, 43, 190)
    else:
        plate_fill, plate_outline = (3, 7, 17, 232), (255, 255, 255, 118)
    plate_draw.rounded_rectangle((plate_left, plate_top, plate_right, plate_bottom),
                                 radius=30, fill=plate_fill, outline=plate_outline, width=2)
    image = Image.alpha_composite(image.convert("RGBA"), plate).convert("RGB")
    draw = ImageDraw.Draw(image, "RGBA")
    word_index = 0
    for line_words in lines:
        widths = [draw.textbbox((0, 0), w, font=font)[2] for w in line_words]
        space = draw.textbbox((0, 0), " ", font=font)[2]
        line_width = sum(widths) + space * max(0, len(line_words) - 1)
        x = (WIDTH - line_width) // 2
        for word, width in zip(line_words, widths):
            if word_index == accent_index:
                color = {"neon": (90, 255, 235, 255), "paper": (145, 72, 18, 255)}.get(style, (255, 190, 105, 255))
            elif word_index % 3 == 1 and style != "control":
                color = {"neon": (245, 100, 255, 255), "paper": (62, 103, 54, 255), "editorial": (135, 220, 225, 255)}.get(style, (117, 229, 226, 255))
            else:
                color = (42, 34, 24, 255) if style == "paper" else (248, 250, 255, 255)
            if style == "paper":
                # Clean dark ink on cream; avoid the heavy shadow that muddies
                # thin serif counters and makes glyphs look distorted.
                draw.text((x, y), word, font=font, fill=color)
            else:
                draw.text((x + 2, y + 3), word, font=font, fill=(0, 0, 0, 150),
                          stroke_width=3, stroke_fill=(0, 0, 0, 120))
                draw.text((x, y), word, font=font, fill=color,
                          stroke_width=1, stroke_fill=(7, 15, 30, 255))
            x += width + space
            word_index += 1
        y += line_height
    image.save(output, "PNG", optimize=True)


def _verify_mp4_streams(target: Path) -> None:
    """Decode both required streams; fail if the muxed file lacks audio or video."""
    ffmpeg = get_ffmpeg_exe()
    subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(target),
         "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"],
        check=True, capture_output=True, text=True,
    )


def render_caption_video(narration: str, output: str, voice: str = "af_heart",
                         speed: float = 2.0, fps: int = FPS,
                         duration_profile: str = LEGACY_REVIEW,
                         caption_style: str = "varied") -> dict:
    """Synthesize each phrase, hold its caption for the exact phrase audio, mux MP4."""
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
    from astra_v2.kokoro_voice import voice_engine
    engine = voice_engine()
    chunks = caption_chunks(narration)
    target = Path(output).expanduser()
    if target.suffix.lower() != ".mp4":
        raise ValueError("Output filename must end in .mp4")
    target.parent.mkdir(parents=True, exist_ok=True)

    if duration_profile not in PROFILES:
        raise ValueError("Unsupported caption duration profile")

    def synthesize_at(requested_speed: float):
        parts, phrase_durations = [], []
        for phrase in chunks:
            samples, sample_rate = engine.create(
                phrase, voice=voice, speed=float(requested_speed), lang="en-us"
            )
            samples = np.asarray(samples, dtype=np.float32)
            if sample_rate != RATE or not len(samples) or not np.isfinite(samples).all():
                raise RuntimeError("Kokoro returned invalid narration audio")
            peak = float(np.max(np.abs(samples)))
            if peak > 0:
                samples = samples * (0.72 / peak)
            parts.append(samples)
            phrase_durations.append(len(samples) / RATE)
        return parts, phrase_durations

    audio_parts, durations = synthesize_at(float(speed))
    pauses = [phrase_pause_seconds(phrase) for phrase in chunks[:-1]]
    actual_duration = sum(durations) + sum(pauses)
    duration_check = validate_duration_profile(
        {"caption_duration_profile": duration_profile}, actual_duration
    )
    if not duration_check["within_profile"]:
        adjusted_speed = _fit_speed_to_duration(float(speed), actual_duration,
                                                duration_profile=duration_profile)
        if abs(adjusted_speed - float(speed)) >= 0.01:
            audio_parts, durations = synthesize_at(adjusted_speed)
            speed = adjusted_speed
            actual_duration = sum(durations) + sum(pauses)
            duration_check = validate_duration_profile(
                {"caption_duration_profile": duration_profile}, actual_duration
            )

    with tempfile.TemporaryDirectory(prefix="astra-caption-") as temp:
        work = Path(temp)
        concat_path = work / "audio.wav"
        combined = []
        for i, samples in enumerate(audio_parts):
            combined.append(samples)
            if i < len(pauses):
                combined.append(np.zeros(int(RATE * pauses[i]), dtype=np.float32))
        pcm = np.concatenate(combined)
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

        manifest = []
        cursor = 0.0
        segment_list = work / "video-segments.txt"
        segment_paths = []
        for index, (phrase, duration) in enumerate(zip(chunks, durations)):
            pause = pauses[index] if index < len(pauses) else 0.0
            segment_duration = duration + pause
            frame = work / f"caption-frame-{index:04d}.png"
            segment = work / f"segment-{index:04d}.mp4"
            _caption_frame(phrase, frame, index, style=caption_style)
            manifest.append({"caption": phrase, "start": round(cursor, 3),
                             "end": round(cursor + duration, 3),
                             "visual": "animated_caption_on_solid_background",
                             "caption_style": caption_style})
            cursor += segment_duration
            zoom_limit = {"control": "1.03", "kinetic": "1.06", "cinematic": "1.09",
                          "editorial": "1.05", "neon": "1.07", "paper": "1.04",
                          "varied": "1.07"}[caption_style]
            zoom_step = "0.0005" if caption_style in {"control", "paper"} else "0.0008"
            # Avoid per-phrase fade-to-black dips: hard cuts keep captions visible
            # continuously while the gentle zoom supplies motion between phrases.
            video_filter = (
                f"zoompan=z='min(zoom+{zoom_step},{zoom_limit})':"
                "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                "d=1:s=1080x1920:fps=30,format=yuv420p"
            )
            segment_command = [
                get_ffmpeg_exe(), "-y",
                "-loop", "1", "-framerate", str(FPS), "-i", str(frame),
                "-t", f"{segment_duration:.6f}", "-an",
                "-vf", video_filter,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-r", str(FPS), "-pix_fmt", "yuv420p", str(segment),
            ]
            subprocess.run(segment_command, check=True, capture_output=True, text=True)
            if not segment.is_file() or segment.stat().st_size < 1024:
                raise RuntimeError(f"FFmpeg did not produce animated caption segment {index}")
            segment_paths.append(segment)

        _write_concat_manifest(segment_list, segment_paths)
        command = [
            get_ffmpeg_exe(), "-y", "-f", "concat", "-safe", "0",
            "-i", str(segment_list), "-i", str(concat_path),
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
            "-af", "highpass=f=75,acompressor=threshold=0.12:ratio=2.2:attack=8:release=110,loudnorm=I=-14:TP=-1.5:LRA=7,alimiter=limit=0.89",
            "-c:a", "aac", "-b:a", "192k", "-shortest",
            "-movflags", "+faststart", str(target),
        ]
        ffmpeg = get_ffmpeg_exe()
        subprocess.run(command, check=True, capture_output=True, text=True)
        if not target.is_file() or target.stat().st_size < 1024:
            raise RuntimeError("FFmpeg did not produce a valid MP4 file")
        # Require both streams to decode before marking the MP4 ready for review.
        _verify_mp4_streams(target)
        captioned_words = sum(len(row["caption"].split()) for row in manifest)
        sidecar = {
            "schema_version": 1, "fps": FPS,
            "caption_duration_profile": duration_profile,
            "narration_pause_profile": "faster_punctuation_adaptive_v2",
            "duration_profile_within_range": duration_check["within_profile"],
            "duration_seconds": round(cursor, 3), "captions": manifest,
            "narration_pause_profile": "punctuation_adaptive_v1",
            "burned_in": True,
            "overlay_method": "animated_caption_zoom_on_cinematic_gradient_background",
            "caption_style": caption_style,
            "audio_loudness_target_lufs": -14,
            "audio_mastering": "highpass_compression_loudness_normalization_limiter",
            "sound_effect_profile": "subtle_synthesized_transition_whoosh_v1",
            "caption_coverage_complete": bool(manifest) and captioned_words == len(narration.split()),
            "captioned_words": captioned_words,
        }
        (target.with_suffix(".captions.json")).write_text(
            json.dumps(sidecar, indent=2), encoding="utf-8")
    return {"output": str(target), "duration_seconds": round(cursor, 3),
            "duration_profile_within_range": duration_check["within_profile"],
            "caption_count": len(chunks), "resolution": "1080x1920",
            "voice": voice, "speed": round(float(speed), 3), "caption_duration_profile": duration_profile,
            "caption_style": caption_style,
            "burned_in_captions": True, "caption_coverage_complete": sidecar["caption_coverage_complete"],
            "quality_check": "passed", "published": False}


def main():
    parser = argparse.ArgumentParser(description="Render narration + captions only")
    parser.add_argument("--script", required=True, help="Text narration")
    parser.add_argument("--output", required=True, help="Destination .mp4")
    parser.add_argument("--voice", default="af_heart")
    parser.add_argument("--speed", type=float, default=2.0)
    parser.add_argument("--duration-profile", choices=sorted(PROFILES), default=LEGACY_REVIEW)
    parser.add_argument("--caption-style", choices=("control", "kinetic", "cinematic", "editorial", "neon", "paper", "varied"),
                        default="varied")
    args = parser.parse_args()
    print(json.dumps(render_caption_video(args.script, args.output, args.voice, args.speed,
                                         duration_profile=args.duration_profile,
                                         caption_style=args.caption_style), indent=2))


if __name__ == "__main__":
    main()
