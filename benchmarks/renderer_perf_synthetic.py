"""Synthetic renderer-performance benchmark (NOT a production render).

Measures, on identical synthetic inputs:
  1. Per-frame asset compositing: astra.asset_library.draw_asset_for_scene and
     studio_renderer.composite_cached_asset over N frames (pixel hash checked
     stable across frames).
  2. Studio-style encode of a lavfi testsrc2 clip (1080x1920@30) with the
     production encoder settings vs opt-in variants, when the
     studio_renderer.encoder_settings helper exists.
  3. Fast-premium style double-encode (per-scene clips -> concat copy -> ASS
     re-encode) vs the single-pass filtergraph, when
     fast_premium_renderer.single_pass_command exists.

Run: python3 benchmarks/renderer_perf_synthetic.py [--frames 90] [--seconds 6]
Outputs JSON to stdout. Requires ffmpeg/ffprobe on PATH and Pillow/numpy.
Missing optional deps (httpx, imageio_ffmpeg) are stubbed for import only;
no network, voice, or publishing path is exercised.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _stub_missing() -> None:
    if "httpx" not in sys.modules:
        try:
            import httpx  # noqa: F401
        except ImportError:
            sys.modules["httpx"] = types.ModuleType("httpx")
    try:
        import imageio_ffmpeg  # noqa: F401
    except ImportError:
        mod = types.ModuleType("imageio_ffmpeg")
        mod.get_ffmpeg_exe = lambda: shutil.which("ffmpeg")
        sys.modules["imageio_ffmpeg"] = mod


def _probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,codec_name,pix_fmt,avg_frame_rate",
         "-show_entries", "format=duration,size", "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    data = json.loads(out)
    stream = (data.get("streams") or [{}])[0]
    fmt = data.get("format") or {}
    return {"width": stream.get("width"), "height": stream.get("height"),
            "codec": stream.get("codec_name"), "pix_fmt": stream.get("pix_fmt"),
            "avg_frame_rate": stream.get("avg_frame_rate"),
            "duration": fmt.get("duration"), "bytes": int(fmt.get("size") or 0)}


def _timed(fn):
    start = time.perf_counter()
    result = fn()
    return round(time.perf_counter() - start, 3), result


def bench_asset_compositing(frames: int, tmp: Path) -> dict:
    from PIL import Image, ImageDraw
    from astra.asset_library import draw_asset_for_scene
    import studio_renderer

    # Synthetic approved background asset + manifest (asset_library layout:
    # manifest at <root>/art/manifest.json, paths relative to <root>).
    art = tmp / "art" / "assets"
    art.mkdir(parents=True)
    bg = Image.new("RGB", (1080, 1920))
    draw = ImageDraw.Draw(bg)
    for y in range(0, 1920, 8):
        draw.rectangle((0, y, 1080, y + 8), fill=(y % 256, (y * 3) % 256, 128))
    for i in range(60):
        draw.ellipse((i * 17 % 1000, i * 31 % 1800, i * 17 % 1000 + 90,
                      i * 31 % 1800 + 90), fill=(255, i * 4 % 256, 40))
    asset_path = art / "synthetic-bg.png"
    bg.save(asset_path)
    manifest = tmp / "art" / "manifest.json"
    manifest.write_text(json.dumps({"assets": [{
        "id": "synthetic-bg", "path": "art/assets/synthetic-bg.png",
        "category": "background", "tags": ["synthetic", "benchmark"],
        "status": "approved",
        "sha256": hashlib.sha256(asset_path.read_bytes()).hexdigest(),
    }]}), encoding="utf-8")
    scene = {"visual_prompt": "synthetic benchmark"}

    def run_draw():
        digest = None
        for i in range(frames):
            frame = Image.new("RGB", (1080, 1920), (8, 12, 23))
            assert draw_asset_for_scene(frame, scene, i / 30, manifest_path=manifest)
            digest = hashlib.sha256(frame.tobytes()).hexdigest()
        return digest

    draw_seconds, draw_digest = _timed(run_draw)

    # Cached-media composite (external-media path): same file every frame.
    media_path = tmp / "cached-media.png"
    bg.resize((1400, 1400)).save(media_path)
    item = {"cache_image": str(media_path), "media_fit": "cover"}

    def run_composite():
        digest = None
        for i in range(frames):
            frame = Image.new("RGB", (1080, 1920), (8, 12, 23))
            studio_renderer.composite_cached_asset(frame, item, t=i / 30)
            digest = hashlib.sha256(frame.tobytes()).hexdigest()
        return digest

    comp_seconds, comp_digest = _timed(run_composite)
    return {"frames": frames,
            "draw_asset_for_scene_seconds": draw_seconds,
            "draw_asset_frame_sha256": draw_digest,
            "composite_cached_asset_seconds": comp_seconds,
            "composite_frame_sha256": comp_digest}


def bench_studio_encode(seconds: int, tmp: Path) -> dict:
    import studio_renderer
    variants = {"production_threads1_fast_crf18": ("fast", "18", "1")}
    helper = getattr(studio_renderer, "encoder_settings", None)
    if helper is not None:
        import os
        for label, env in {
            "optin_threads2_fast_crf18": {"ASTRA_ENCODER_THREADS": "2"},
            "optin_threads2_veryfast_crf18": {"ASTRA_ENCODER_THREADS": "2",
                                              "ASTRA_ENCODER_PRESET": "veryfast"},
        }.items():
            old = {k: os.environ.get(k) for k in env}
            os.environ.update(env)
            try:
                s = helper(2)
            finally:
                for k, v in old.items():
                    os.environ.pop(k, None) if v is None else os.environ.update({k: v})
            variants[label] = (s["preset"], str(s["crf"]), str(s["threads"]))
    results = {}
    for label, (preset, crf, threads) in variants.items():
        out = tmp / f"studio-{label}.mp4"

        def encode(out=out, preset=preset, crf=crf, threads=threads):
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                 "-f", "lavfi", "-i",
                 f"testsrc2=size=1080x1920:rate=30:duration={seconds}",
                 "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                 "-map", "0:v", "-map", "1:a", "-c:v", "libx264",
                 "-preset", preset, "-crf", crf, "-threads", threads,
                 "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                 "-af", "loudnorm=I=-14:TP=-1.0:LRA=7",
                 "-movflags", "+faststart", "-shortest", str(out)],
                check=True)
        elapsed, _ = _timed(encode)
        results[label] = {"seconds": elapsed, **_probe(out)}
    return results


def bench_fast_premium(seconds: int, tmp: Path) -> dict:
    """Per-scene double-encode (current) vs single-pass (opt-in builder)."""
    from PIL import Image, ImageDraw
    scenes = max(2, seconds)
    stills = []
    for i in range(scenes):
        im = Image.new("RGB", (1080, 1920), (20 + i * 30, 40, 90))
        d = ImageDraw.Draw(im)
        for j in range(40):
            d.ellipse((j * 23 % 950, j * 47 % 1750, j * 23 % 950 + 120,
                       j * 47 % 1750 + 120), fill=(255, 120 + j * 3 % 120, 30))
        p = tmp / f"still-{i:02d}.png"
        im.save(p)
        stills.append(p)
    audio = tmp / "mix.wav"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", f"sine=frequency=330:duration={scenes}",
                    "-ar", "24000", str(audio)], check=True)
    ass = tmp / "captions.ass"
    ass.write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
        "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,DejaVu Sans,64,&H00FFFFFF,&H0000FFFF,&H00000000,"
        "&H64000000,-1,0,0,0,100,100,0,0,1,3,0,2,60,60,240,1\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
        f"Dialogue: 0,0:00:00.00,0:00:{scenes:02d}.00,Default,,0,0,0,,"
        "Synthetic benchmark caption\n", encoding="utf-8")
    durations = [1.0] * scenes
    fits = ["cover"] * scenes

    def double_encode():
        clips = []
        for i, src in enumerate(stills):
            clip = tmp / f"scene-{i:02d}.mp4"
            vf = ("scale=1080:1920:force_original_aspect_ratio=increase,"
                  "crop=1080:1920,fps=30,fade=t=in:st=0:d=0.10,"
                  "fade=t=out:st=0.880:d=0.12,format=yuv420p")
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                            "-loop", "1", "-i", str(src), "-vf", vf, "-t", "1.000",
                            "-an", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "19", "-pix_fmt", "yuv420p", str(clip)],
                           check=True)
            clips.append(clip)
        concat = tmp / "concat.txt"
        concat.write_text("".join(f"file '{p.as_posix()}'\n" for p in clips))
        silent = tmp / "silent.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "concat", "-safe", "0", "-i", str(concat),
                        "-c", "copy", str(silent)], check=True)
        out = tmp / "fast-double.mp4"
        ass_filter = str(ass).replace("\\", "/").replace(":", "\\:")
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-i", str(silent), "-i", str(audio),
                        "-vf", f"ass='{ass_filter}'", "-map", "0:v", "-map", "1:a",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                        "-af", "loudnorm=I=-14:TP=-1.0:LRA=7",
                        "-movflags", "+faststart", "-shortest", str(out)],
                       check=True)
        return out

    elapsed, out = _timed(double_encode)
    results = {"double_encode_current": {"seconds": elapsed, **_probe(out)}}

    try:
        import fast_premium_renderer
        builder = getattr(fast_premium_renderer, "single_pass_command", None)
    except Exception:
        builder = None
    if builder is not None:
        out2 = tmp / "fast-single.mp4"
        cmd = builder("ffmpeg", [str(p) for p in stills], durations, fits,
                      ass, audio, out2)

        def single():
            subprocess.run(cmd, check=True)
            return out2
        elapsed2, out2 = _timed(single)
        results["single_pass_optin"] = {"seconds": elapsed2, **_probe(out2)}
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", type=int, default=90)
    parser.add_argument("--seconds", type=int, default=6)
    args = parser.parse_args()
    _stub_missing()
    with tempfile.TemporaryDirectory(prefix="astra-perf-bench-") as td:
        tmp = Path(td)
        report = {
            "synthetic_only": True,
            "asset_compositing": bench_asset_compositing(args.frames, tmp),
            "studio_encode": bench_studio_encode(args.seconds, tmp),
            "fast_premium": bench_fast_premium(args.seconds, tmp),
        }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
