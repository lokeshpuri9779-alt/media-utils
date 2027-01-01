"""Synthetic proof for astra_v2.animation_engine (NOT a production video).

Builds a procedural "Backwards Banyan"-ish scene with zero external
assets -- dusk sky gradient, layered banyan silhouettes (parallax),
a crow sprite, a Dadi figure with lip-flap, diyas, falling leaves --
and renders ~3 s at 540x960/30fps (half-res proof; 1080x1920 is 4x the
pixels, see metrics scaling note) twice:

* before: static composite + pillow_scene_motion tiny zoom (0.012)
* after:  full engine (keyframed camera, parallax, acting, lip-flap,
          particles)

Outputs clip(s), contact sheet and metrics JSON to
~/workspace/goals/astra-video-engine-audit-and-improvements/files/
animation-proof/ (override: ASTRA_ANIMATION_PROOF_DIR).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import statistics
import subprocess
import time
from pathlib import Path

import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from astra_v2 import animation_engine as ae
from astra_v2.pillow_scene_motion import camera_motion

W, H, FPS, DURATION = 540, 960, 30, 3.0
LW, LH = 660, 1080                      # oversized layers: parallax headroom
DIYA_ANCHORS = ((70, 868), (150, 892), (405, 888), (478, 862))


# ------------------------------------------------------------ scene build
def _sky() -> Image.Image:
    top = np.array([38, 34, 84], dtype=np.float32)       # dusk indigo
    mid = np.array([146, 74, 96], dtype=np.float32)      # mauve
    low = np.array([238, 150, 82], dtype=np.float32)     # amber horizon
    grad = np.zeros((LH, LW, 3), dtype=np.float32)
    for y in range(LH):
        p = y / LH
        grad[y, :] = top + (mid - top) * (p / 0.55) if p < 0.55 \
            else mid + (low - mid) * ((p - 0.55) / 0.45)
    img = Image.fromarray(grad.astype(np.uint8), "RGB").convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    rng = np.random.default_rng(42)
    for x, y, r in zip(rng.random(90) * LW, rng.random(90) * LH * 0.4,
                       rng.random(90) * 1.6 + 0.5):
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 244, 214, 170))
    d.ellipse((LW * 0.68, LH * 0.10, LW * 0.68 + 74, LH * 0.10 + 74),
              fill=(250, 232, 190, 255))                  # moon
    d.ellipse((LW * 0.68 + 26, LH * 0.10 - 8, LW * 0.68 + 92, LH * 0.10 + 66),
              fill=(52, 42, 92, 255))                     # crescent bite
    return img


def _banyan_layer(colour, trunk_x, canopy_y, scale, seed) -> Image.Image:
    """Silhouette banyan: trunk, limbs, canopy blobs, hanging roots."""
    img = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    rng = np.random.default_rng(seed)
    base_y = LH * 0.98
    d.polygon([(trunk_x - 46 * scale, base_y), (trunk_x - 20 * scale, canopy_y),
               (trunk_x + 22 * scale, canopy_y), (trunk_x + 52 * scale, base_y)],
              fill=colour)
    for i in range(7):                                    # limbs
        ang = math.pi * (0.08 + 0.84 * i / 6)
        ex = trunk_x + math.cos(ang) * 250 * scale * (0.7 + rng.random() * 0.5)
        ey = canopy_y - math.sin(ang) * 120 * scale
        d.line((trunk_x, canopy_y + 30 * scale, ex, ey),
               fill=colour, width=max(3, int(17 * scale)))
        for _ in range(9):                                # canopy blobs
            cx, cy = ex + (rng.random() - 0.5) * 150 * scale, \
                ey + (rng.random() - 0.5) * 90 * scale
            r = (26 + rng.random() * 44) * scale
            d.ellipse((cx - r, cy - r * 0.62, cx + r, cy + r * 0.62), fill=colour)
    for i in range(16):                                   # aerial roots
        x = trunk_x + (rng.random() - 0.5) * 430 * scale
        top = canopy_y + rng.random() * 60 * scale
        sway = (rng.random() - 0.5) * 30
        d.line((x, top, x + sway, base_y - rng.random() * 130 * scale),
               fill=colour, width=max(2, int(5 * scale)))
    return img


def _ground() -> Image.Image:
    img = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle((0, LH * 0.86, LW, LH), fill=(26, 30, 34, 255))
    d.ellipse((-80, LH * 0.80, LW * 0.55, LH * 0.94), fill=(34, 40, 40, 255))
    d.ellipse((LW * 0.45, LH * 0.82, LW + 80, LH * 0.96), fill=(30, 36, 38, 255))
    for x, y in DIYA_ANCHORS:                             # diya bowls
        cx, cy = x + 60, y + 60                           # layer offset comp.
        d.polygon([(cx - 17, cy + 6), (cx + 17, cy + 6), (cx + 9, cy + 17),
                   (cx - 9, cy + 17)], fill=(120, 62, 34, 255))
    return img


def _crow() -> Image.Image:
    img = Image.new("RGBA", (190, 150), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    d.polygon([(28, 92), (4, 138), (52, 124), (66, 100)], fill=(18, 18, 28, 255))  # tail
    d.ellipse((34, 44, 138, 122), fill=(26, 26, 40, 255))                          # body
    d.ellipse((52, 58, 126, 112), fill=(44, 48, 78, 255))                          # wing
    d.ellipse((116, 18, 172, 74), fill=(30, 30, 46, 255))                          # head
    d.polygon([(166, 40), (190, 50), (164, 58)], fill=(232, 164, 60, 255))         # beak
    d.ellipse((140, 36, 152, 48), fill=(250, 246, 230, 255))                       # eye
    d.ellipse((144, 39, 150, 45), fill=(10, 10, 14, 255))
    d.line((86, 118, 84, 146), fill=(60, 48, 34, 255), width=5)                    # legs
    d.line((108, 118, 112, 146), fill=(60, 48, 34, 255), width=5)
    return img


def _dadi() -> tuple[Image.Image, tuple]:
    img = Image.new("RGBA", (170, 260), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    d.polygon([(85, 84), (28, 256), (142, 256)], fill=(148, 44, 72, 255))  # sari
    d.polygon([(85, 84), (142, 256), (108, 256), (72, 110)], fill=(196, 84, 60, 255))
    d.line((85, 96, 44, 168), fill=(120, 36, 60, 255), width=17)           # arms
    d.line((85, 96, 128, 160), fill=(120, 36, 60, 255), width=17)
    d.ellipse((52, 8, 118, 82), fill=(214, 164, 124, 255))                 # face
    d.arc((50, 2, 120, 70), 180, 360, fill=(226, 224, 218, 255), width=13)  # grey hair
    d.ellipse((76, 0, 96, 20), fill=(226, 224, 218, 255))                  # bun
    d.ellipse((66, 40, 76, 50), fill=(24, 18, 16, 255))                    # eyes
    d.ellipse((94, 40, 104, 50), fill=(24, 18, 16, 255))
    d.ellipse((81, 34, 89, 42), fill=(196, 48, 52, 255))                   # bindi
    return img, (72, 56, 98, 76)                                           # mouth box


def build_layers():
    return [
        ae.Layer(_sky(), depth=0.05, offset=(-60, -60), name="sky"),
        ae.Layer(_banyan_layer((52, 44, 84, 235), LW * 0.22, LH * 0.42, 0.62, 5),
                 depth=0.25, offset=(-60, -60), name="far_banyan"),
        ae.Layer(_banyan_layer((24, 34, 36, 255), LW * 0.56, LH * 0.30, 1.0, 9),
                 depth=0.55, offset=(-60, -60), name="hero_banyan"),
        ae.Layer(_ground(), depth=0.85, offset=(-60, -60), name="ground_diyas"),
    ]


# --------------------------------------------------------------- rendering
_CROW, (_DADI, _MOUTH) = _crow(), _dadi()
_PARTICLES = [ae.ParticleSystem("leaves", (W, H), count=30, seed=21),
              ae.ParticleSystem("dust", (W, H), count=34, seed=22),
              ae.ParticleSystem("diya_flicker", (W, H), seed=23,
                                anchors=DIYA_ANCHORS)]
_CAMERA_PATH = [ae.Keyframe(0.0, ae.camera_at("push_in", 0.0), "ease_in_out"),
                ae.Keyframe(1.0, ae.camera_at("push_in", 1.0), "ease_in_out"),
                ae.Keyframe(2.0, ae.camera_at("orbit_arc", 0.65), "ease_in_out"),
                ae.Keyframe(3.0, ae.Camera(x=-0.03, y=-0.02, zoom=1.24,
                                           rotation=-1.2), "linear")]

def _envelope(t: float) -> float:
    """Synthetic narration amplitude: syllable bursts with pauses."""
    if t % 1.0 > 0.78:
        return 0.0
    return 0.25 + 0.65 * abs(math.sin(t * 11.0)) * abs(math.sin(t * 2.3))

def render_after(layers, t: float) -> Image.Image:
    warped = ae.time_warp(min(1.0, t / DURATION), "slowmo_reveal") * DURATION
    camera = ae.sample_camera_path(_CAMERA_PATH, warped)
    frame = ae.composite_parallax((W, H), layers, camera)
    # Kalu the crow: idle -> gesture -> head-turn across the three seconds
    if t < 1.0:
        crow_pose = ae.acting_pose("idle_bob", t, duration=1.0)
    elif t < 2.0:
        crow_pose = ae.acting_pose("gesture_point", t - 1.0, duration=1.0,
                                   expression="mischievous")
    else:
        crow_pose = ae.acting_pose("head_turn", t - 2.0, duration=1.0,
                                   expression="curious")
    hop = -14 * abs(math.sin(math.pi * max(0.0, t - 2.0))) if t >= 2.0 else 0
    frame = ae.paste_sprite(frame, _CROW, (352, 402 + hop), crow_pose)
    # Dadi speaks (lip-flap from the envelope), expression swaps at 1.5 s
    expr = ae.expression_at(t, [(0.0, "curious"), (1.5, "awestruck")])
    dadi_pose = ae.acting_pose("idle_bob", t, duration=DURATION,
                               envelope=_envelope, expression=expr)
    frame = ae.paste_sprite(frame, _DADI, (168, 716), dadi_pose, mouth_box=_MOUTH)
    for system in _PARTICLES:
        frame = system.draw(frame, t)
    return ae.apply_camera(frame, ae.Camera(zoom=1.0))  # no-op guard rail

def render_before(layers, t: float) -> Image.Image:
    """Current production grammar: static composite + tiny 0.012 zoom."""
    frame = ae.composite_parallax((W, H), layers, ae.Camera())
    frame = ae.paste_sprite(frame, _CROW, (352, 402))
    frame = ae.paste_sprite(frame, _DADI, (168, 716))
    return camera_motion(frame, t)          # pillow_scene_motion, strength .012


def _encode(frames, path: Path) -> float:
    start = time.perf_counter()
    proc = subprocess.run(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
         "-preset", "veryfast", "-movflags", "+faststart", str(path)],
        input=b"".join(f.tobytes() for f in frames),
        capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode()[-800:])
    return time.perf_counter() - start


def _metrics(frames, render_ms):
    diffs, hashes = [], []
    prev = None
    for frame in frames:
        small = np.asarray(frame.resize((135, 240)), dtype=np.float32)
        if prev is not None:
            diffs.append(float(np.abs(small - prev).mean()))
        prev = small
        hashes.append(ae.frame_hash(frame))
    return {"mean_abs_frame_diff": round(statistics.mean(diffs), 4),
            "max_abs_frame_diff": round(max(diffs), 4),
            "distinct_frame_hashes": len(set(hashes)),
            "frames": len(frames),
            "render_ms_per_frame_mean": round(statistics.mean(render_ms), 2),
            "render_ms_per_frame_p95": round(
                sorted(render_ms)[max(0, int(0.95 * len(render_ms)) - 1)], 2),
            "first_hash": hashes[0], "mid_hash": hashes[len(hashes) // 2],
            "last_hash": hashes[-1]}


def run(out_dir=None) -> dict:
    out = Path(out_dir or os.environ.get(
        "ASTRA_ANIMATION_PROOF_DIR",
        Path.home() / "workspace/goals/astra-video-engine-audit-and-"
                      "improvements/files/animation-proof"))
    out.mkdir(parents=True, exist_ok=True)
    layers = build_layers()
    times = ae.frame_times(DURATION, FPS)

    results = {}
    rendered = {}
    for label, renderer in (("before", render_before), ("after", render_after)):
        frames, ms = [], []
        for t in times:
            start = time.perf_counter()
            frames.append(renderer(layers, t))
            ms.append((time.perf_counter() - start) * 1000)
        rendered[label] = frames
        results[label] = _metrics(frames, ms)
        results[label]["encode_s"] = round(
            _encode(frames, out / f"banyan_{label}_540x960.mp4"), 2)
        results[label]["clip_bytes"] = (out / f"banyan_{label}_540x960.mp4").stat().st_size

    # contact sheet: before row over after row, 6 samples each
    sheet = Image.new("RGB", (6 * 180, 2 * 340), (12, 12, 18))
    draw = ImageDraw.Draw(sheet)
    for row, label in enumerate(("before", "after")):
        for col in range(6):
            frame = rendered[label][col * (len(times) - 1) // 5]
            sheet.paste(frame.resize((180, 320)), (col * 180, row * 340 + 20))
        draw.text((6, row * 340 + 4), label.upper(), fill=(255, 255, 255))
    sheet.save(out / "contact_sheet.png")

    deterministic = ae.frame_hash(render_after(layers, 1.5)) == \
        ae.frame_hash(render_after(layers, 1.5))
    report = {
        "proof": "synthetic only -- not a production video",
        "resolution": f"{W}x{H}", "fps": FPS, "duration_s": DURATION,
        "scaling_note": "1080x1920 = 4x pixels; expect ~3.5-4x render "
                        "ms/frame (particle/draw costs scale sub-linearly)",
        "est_1080p_render_ms_per_frame_after": round(
            results["after"]["render_ms_per_frame_mean"] * 3.8, 1),
        "deterministic_rerender_hash_match": deterministic,
        "fps_plan_55s_short": ae.plan_fps(55.0).as_dict(),
        "fps_plan_3s_proof": ae.plan_fps(DURATION, width=W, height=H).as_dict(),
        "motion_diff_ratio_after_over_before": round(
            results["after"]["mean_abs_frame_diff"] /
            max(1e-9, results["before"]["mean_abs_frame_diff"]), 1),
        "before": results["before"], "after": results["after"],
        "outputs": [str(out / n) for n in
                    ("banyan_after_540x960.mp4", "banyan_before_540x960.mp4",
                     "contact_sheet.png", "metrics.json")],
    }
    (out / "metrics.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
