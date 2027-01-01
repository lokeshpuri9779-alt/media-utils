"""Best-animation upgrade for the Astra Pillow renderer (opt-in, ₹0).

Audit (base 2c9a415): the only general motion today is
``pillow_scene_motion.camera_motion`` -- one tiny zoom (strength 0.012,
same 7 s cycle for every beat, off by default) -- plus the fiction-only
``studio_renderer._apply_story_camera`` (zoom 1.008->1.045 on the visual
stage). ``transition_planner`` plans cut/fade/slide/zoom/dissolve but is
unwired; ``motion_curves`` has smoothstep + limb poses. Nothing provides
parallax depth, acting, lip-flap, particles, speed ramps or an fps
strategy, so beats read as a still with a slow push.

This module is the missing animation grammar as a pure, deterministic
PIL+numpy layer. It edits no renderer: the seam is one opt-in call on
the pre-caption visual stage (see docs/ANIMATION_ENGINE.md). With
``ASTRA_ANIMATION`` unset every entry point is an identity no-op.
Vocabulary aligns with variety.py (camera moves / acting beats /
expressions) and transition_planner kinds. No assets, no network,
no paid APIs; same inputs -> same pixels.
"""
from __future__ import annotations

import hashlib
import math
import os
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw

ENV_FLAG = "ASTRA_ANIMATION"
MAX_PARTICLES = 240          # hard bound: 2-vCPU runner perf budget
MAX_ROTATION_DEG = 3.0       # rotation-lite only; more reads as a mistake
MAX_ZOOM = 1.35


def enabled(env=None) -> bool:
    """Opt-in flag; default off preserves current renderer behaviour."""
    source = os.environ if env is None else env
    try:
        return str(source.get(ENV_FLAG, "0")).strip() == "1"
    except Exception:
        return False


def _clamp01(v: float) -> float:
    v = float(v)
    if not math.isfinite(v):
        raise ValueError("value must be finite")
    return max(0.0, min(1.0, v))


# ---------------------------------------------------------------- easing
def linear(t): return _clamp01(t)
def ease_in(t): t = _clamp01(t); return t * t * t
def ease_out(t): t = _clamp01(t); return 1.0 - (1.0 - t) ** 3
def ease_in_out(t):
    t = _clamp01(t)
    return 4 * t ** 3 if t < 0.5 else 1.0 - (-2 * t + 2) ** 3 / 2.0
def smoothstep(t): t = _clamp01(t); return t * t * (3.0 - 2.0 * t)

_C1, _C3 = 1.70158, 2.70158  # standard back-easing constants

def ease_in_back(t):
    """Anticipation: pulls back below 0 before moving (wind-up)."""
    t = _clamp01(t); return _C3 * t ** 3 - _C1 * t ** 2

def ease_out_back(t):
    """Overshoot: passes 1 then settles (pop / landing)."""
    t = _clamp01(t); return 1.0 + _C3 * (t - 1) ** 3 + _C1 * (t - 1) ** 2

def ease_in_out_back(t):
    t = _clamp01(t); c = _C1 * 1.525
    if t < 0.5:
        return ((2 * t) ** 2 * ((c + 1) * 2 * t - c)) / 2.0
    return (((2 * t - 2) ** 2) * ((c + 1) * (2 * t - 2) + c) + 2) / 2.0

def elastic_lite(t):
    """Damped spring, amplitude capped so sprites never leave frame."""
    t = _clamp01(t)
    if t in (0.0, 1.0):
        return t
    return 1.0 + 0.35 * (2.0 ** (-8.0 * t)) * math.sin((t * 8.0 - 0.75) * (2 * math.pi / 3.0))

def bounce(t):
    """Ease-out bounce (landing hops), endpoints exact."""
    t = _clamp01(t); n1, d1 = 7.5625, 2.75
    if t < 1 / d1: return n1 * t * t
    if t < 2 / d1: t -= 1.5 / d1; return n1 * t * t + 0.75
    if t < 2.5 / d1: t -= 2.25 / d1; return n1 * t * t + 0.9375
    t -= 2.625 / d1; return n1 * t * t + 0.984375

EASINGS = {"linear": linear, "ease_in": ease_in, "ease_out": ease_out,
           "ease_in_out": ease_in_out, "smoothstep": smoothstep,
           "ease_in_back": ease_in_back, "ease_out_back": ease_out_back,
           "ease_in_out_back": ease_in_out_back, "back": ease_out_back,
           "elastic_lite": elastic_lite, "elastic": elastic_lite,
           "bounce": bounce}

def ease(name: str, t: float) -> float:
    try:
        return EASINGS[name](t)
    except KeyError:
        raise ValueError(f"unknown easing {name!r}") from None


# ---------------------------------------------------------- squash/stretch
def squash_factors(amount: float) -> tuple[float, float]:
    """(scale_x, scale_y) for squash ``amount`` in [-0.5, 0.5].

    Positive = stretch tall. Volume-preserving-ish: sx * sy == 1, so a
    landing squash widens exactly as much as it shortens.
    """
    a = max(-0.5, min(0.5, float(amount)))
    sy = 1.0 + a
    return (1.0 / sy, sy)

def squash_stretch(sprite: Image.Image, amount: float) -> Image.Image:
    if amount == 0:
        return sprite
    sx, sy = squash_factors(amount)
    w, h = sprite.size
    return sprite.resize((max(1, round(w * sx)), max(1, round(h * sy))),
                         Image.Resampling.BILINEAR)


# ----------------------------------------------------------------- camera
CAMERA_MOVES = ("push_in", "pull_back", "pan_left", "pan_right",
                "parallax_drift", "shake_reveal", "whip_cliffhanger",
                "orbit_arc", "crane_up", "static_hold")
_MOVE_ALIASES = {"push": "push_in", "pull": "pull_back", "pan": "pan_right",
                 "orbit": "orbit_arc", "shake": "shake_reveal",
                 "whip": "whip_cliffhanger", "crane": "crane_up",
                 "static": "static_hold", "drift": "parallax_drift"}

@dataclass(frozen=True)
class Camera:
    """x/y are offsets as a fraction of frame width/height (bounded)."""
    x: float = 0.0
    y: float = 0.0
    zoom: float = 1.0
    rotation: float = 0.0  # degrees, lite

    def bounded(self) -> "Camera":
        return Camera(max(-0.12, min(0.12, self.x)),
                      max(-0.12, min(0.12, self.y)),
                      max(1.0, min(MAX_ZOOM, self.zoom)),
                      max(-MAX_ROTATION_DEG, min(MAX_ROTATION_DEG, self.rotation)))

def _seeded_unit(*parts) -> float:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:8], "big") / 2**64

def camera_at(move: str, progress: float, *, seed=0,
              easing: str = "ease_in_out") -> Camera:
    """Camera for a beat move at ``progress`` 0..1. Deterministic."""
    move = _MOVE_ALIASES.get(move, move)
    if move not in CAMERA_MOVES:
        raise ValueError(f"unknown camera move {move!r}")
    p = _clamp01(progress)
    e = ease(easing, p)
    if move == "static_hold":
        cam = Camera(zoom=1.02)
    elif move == "push_in":
        cam = Camera(zoom=1.02 + 0.16 * e, y=-0.01 * e)
    elif move == "pull_back":
        cam = Camera(zoom=1.18 - 0.16 * e)
    elif move == "pan_left":
        cam = Camera(x=0.05 - 0.10 * e, zoom=1.12)
    elif move == "pan_right":
        cam = Camera(x=-0.05 + 0.10 * e, zoom=1.12)
    elif move == "parallax_drift":
        cam = Camera(x=-0.04 + 0.08 * e, y=0.01 * math.sin(e * math.pi), zoom=1.10)
    elif move == "orbit_arc":
        ang = math.pi * (0.15 + 0.7 * e)
        cam = Camera(x=0.045 * math.cos(ang), y=-0.02 * math.sin(ang),
                     zoom=1.10 + 0.04 * math.sin(e * math.pi),
                     rotation=-1.5 + 3.0 * e)
    elif move == "crane_up":
        cam = Camera(y=0.05 - 0.10 * e, zoom=1.12 - 0.04 * e)
    elif move == "shake_reveal":
        decay = (1.0 - p) ** 1.5
        fx = math.sin(p * 55.0 + _seeded_unit(seed, "sx") * 6.28)
        fy = math.cos(p * 47.0 + _seeded_unit(seed, "sy") * 6.28)
        cam = Camera(x=0.018 * decay * fx, y=0.014 * decay * fy,
                     zoom=1.14 - 0.06 * e, rotation=1.2 * decay * fx)
    else:  # whip_cliffhanger: fast ease-in rush, ends hot for the cut
        w = p ** 3
        cam = Camera(x=-0.09 * w, zoom=1.04 + 0.28 * w, rotation=-2.5 * w)
    return cam.bounded()

@dataclass(frozen=True)
class Keyframe:
    t: float
    camera: Camera
    easing: str = "ease_in_out"  # easing into the *next* keyframe

def sample_camera_path(keyframes, t: float) -> Camera:
    """Interpolate a keyframed camera path (x, y, zoom, rotation)."""
    if not keyframes:
        return Camera()
    frames = sorted(keyframes, key=lambda k: k.t)
    if t <= frames[0].t:
        return frames[0].camera.bounded()
    if t >= frames[-1].t:
        return frames[-1].camera.bounded()
    for a, b in zip(frames, frames[1:]):
        if a.t <= t <= b.t:
            span = max(1e-9, b.t - a.t)
            e = ease(a.easing, (t - a.t) / span)
            lerp = lambda u, v: u + (v - u) * e
            return Camera(lerp(a.camera.x, b.camera.x),
                          lerp(a.camera.y, b.camera.y),
                          lerp(a.camera.zoom, b.camera.zoom),
                          lerp(a.camera.rotation, b.camera.rotation)).bounded()
    return frames[-1].camera.bounded()

def apply_camera(frame: Image.Image, camera: Camera) -> Image.Image:
    """Edge-safe crop/zoom/rotate-lite. Identity at zoom 1, no offset."""
    cam = camera.bounded()
    if cam == Camera():
        return frame
    w, h = frame.size
    crop_w, crop_h = max(1, round(w / cam.zoom)), max(1, round(h / cam.zoom))
    cx = w / 2 + cam.x * w
    cy = h / 2 + cam.y * h
    left = max(0, min(w - crop_w, round(cx - crop_w / 2)))
    top = max(0, min(h - crop_h, round(cy - crop_h / 2)))
    out = frame.crop((left, top, left + crop_w, top + crop_h)).resize(
        (w, h), Image.Resampling.BILINEAR)
    if cam.rotation:
        # Zoom already overscans, so rotation corners stay covered.
        out = out.rotate(cam.rotation, resample=Image.Resampling.BILINEAR,
                         center=(w / 2, h / 2))
    return out

# -------------------------------------------------------------- time warp
TIME_WARPS = ("linear", "slowmo_reveal", "fast_escalation", "hold_then_rush")

def time_warp(progress: float, mode: str = "linear") -> float:
    """Speed ramp: map wall-clock progress to story progress (monotonic).

    slowmo_reveal lingers early then catches up; fast_escalation starts
    hot and keeps accelerating; hold_then_rush freezes then rushes.
    """
    p = _clamp01(progress)
    if mode == "linear":
        return p
    if mode == "slowmo_reveal":
        return p * p * (3 - 2 * p) if p < 0.7 else \
            smoothstep(0.7) + (1 - smoothstep(0.7)) * ease_out((p - 0.7) / 0.3)
    if mode == "fast_escalation":
        return 1.0 - (1.0 - p) ** 2.2
    if mode == "hold_then_rush":
        return 0.08 * p if p < 0.55 else 0.044 + 0.956 * ease_in((p - 0.55) / 0.45)
    raise ValueError(f"unknown time warp {mode!r}")


# --------------------------------------------------------------- parallax
@dataclass
class Layer:
    image: Image.Image
    depth: float = 0.5        # 0 = far (barely moves), 1 = near (full)
    offset: tuple = (0, 0)    # base paste position
    opacity: float = 1.0
    wrap: bool = False        # tile horizontally/vertically instead of clamp
    name: str = ""

    def __post_init__(self):
        self.depth = max(0.0, min(1.0, float(self.depth)))
        self.opacity = _clamp01(self.opacity)

def layer_offset(layer: Layer, camera: Camera, size) -> tuple[int, int]:
    """Paste position: nearer layers travel further against the camera."""
    w, h = size
    dx = round(layer.offset[0] - camera.x * w * layer.depth)
    dy = round(layer.offset[1] - camera.y * h * layer.depth)
    lw, lh = layer.image.size
    if not layer.wrap:  # clamp so an oversized layer never exposes an edge
        if lw >= w:
            dx = max(w - lw, min(0, dx))
        if lh >= h:
            dy = max(h - lh, min(0, dy))
    return dx, dy

def composite_parallax(size, layers, camera: Camera = Camera(),
                       background=(0, 0, 0)) -> Image.Image:
    """Composite depth layers far->near under a camera. Edge-safe."""
    canvas = Image.new("RGBA", size, tuple(background) + (255,))
    for layer in sorted(layers, key=lambda l: l.depth):
        img = layer.image
        if img.mode != "RGBA":
            img = img.convert("RGBA")
        if layer.opacity < 1.0:
            alpha = img.getchannel("A").point(lambda a: int(a * layer.opacity))
            img = img.copy(); img.putalpha(alpha)
        dx, dy = layer_offset(layer, camera, size)
        if layer.wrap:
            lw, lh = img.size
            for ty in range(dy % lh - lh, size[1], lh):
                for tx in range(dx % lw - lw, size[0], lw):
                    canvas.alpha_composite(img, (tx, ty))
        else:
            # Crop to the visible rect first: alpha_composite otherwise
            # blends the whole oversized layer every frame (perf budget).
            x0, y0 = max(0, -dx), max(0, -dy)
            x1 = min(img.size[0], size[0] - dx)
            y1 = min(img.size[1], size[1] - dy)
            if x1 > x0 and y1 > y0:
                canvas.alpha_composite(img.crop((x0, y0, x1, y1)),
                                       (dx + x0, dy + y0))
    return canvas.convert("RGB")


# ----------------------------------------------------------------- acting
ACTING_BEATS = ("idle_bob", "gesture_point", "head_turn", "expression_swap",
                "step_forward", "recoil", "look_to_camera", "prop_lift")
EXPRESSIONS = ("curious", "alarmed", "determined", "joyful", "suspicious",
               "relieved", "awestruck", "mischievous")
_BEAT_ALIASES = {"gesture": "gesture_point", "step": "step_forward",
                 "idle": "idle_bob", "breathing": "idle_bob"}

@dataclass(frozen=True)
class Pose:
    dx: float = 0.0          # fraction of sprite width
    dy: float = 0.0          # fraction of sprite height (down positive)
    rotation: float = 0.0    # degrees
    scale_x: float = 1.0
    scale_y: float = 1.0
    squash: float = 0.0      # fed to squash_factors
    expression: str = "curious"
    mouth_open: float = 0.0  # 0..1

def envelope_to_mouth(amplitude: float) -> float:
    """Narration amplitude (0..1, RMS-ish) -> mouth openness 0..1.

    Dead-zone below 0.04 (silence = closed), soft knee above, so quiet
    speech still flaps visibly without pinning open on loud peaks.
    """
    a = abs(float(amplitude))
    if not math.isfinite(a):
        return 0.0
    if a <= 0.04:
        return 0.0
    return _clamp01(1.0 - math.exp(-3.2 * (a - 0.04)))

def mouth_openness(envelope, t: float, *, sample_rate: float = 30.0) -> float:
    """Mouth openness at time ``t`` from a scalar, sequence or callable
    amplitude envelope. Sequences are linearly interpolated."""
    if envelope is None:
        return 0.0
    if callable(envelope):
        return envelope_to_mouth(envelope(t))
    if isinstance(envelope, (int, float)):
        return envelope_to_mouth(envelope)
    seq = list(envelope)
    if not seq:
        return 0.0
    pos = max(0.0, min(len(seq) - 1.0, t * sample_rate))
    i = int(pos)
    if i >= len(seq) - 1:
        return envelope_to_mouth(seq[-1])
    frac = pos - i
    return envelope_to_mouth(seq[i] * (1 - frac) + seq[i + 1] * frac)

def expression_at(t: float, schedule) -> str:
    """Expression from [(start_t, name), ...]; swaps are instant (a cut
    on the face is the grammar -- ease the head, not the expression)."""
    current = schedule[0][1] if schedule else "curious"
    for start, name in schedule:
        if t >= start:
            current = name
    return current

def acting_pose(beat: str, t: float, *, duration: float = 2.0,
                envelope=None, expression: str = "curious") -> Pose:
    """Procedural acting for a sprite: breathing, gesture, recoil, step,
    fake head-turn (scale-x foreshortening), expression swap timing."""
    beat = _BEAT_ALIASES.get(beat, beat)
    if beat not in ACTING_BEATS:
        raise ValueError(f"unknown acting beat {beat!r}")
    p = _clamp01(t / duration) if duration > 0 else 0.0
    mouth = mouth_openness(envelope, t)
    breath = math.sin(2 * math.pi * t / 2.6)          # ~breathing rate
    bob = -0.012 * (0.5 + 0.5 * breath)
    if beat == "idle_bob":
        return Pose(dy=bob, scale_y=1.0 + 0.008 * breath,
                    expression=expression, mouth_open=mouth)
    if beat == "gesture_point":
        g = ease_out_back(min(1.0, p * 1.6)) if p < 0.75 else \
            1.0 - ease_in_out((p - 0.75) / 0.25)
        return Pose(dx=0.05 * g, dy=bob - 0.02 * g, rotation=-6.0 * g,
                    expression=expression, mouth_open=mouth)
    if beat == "head_turn":
        turn = math.sin(math.pi * ease_in_out(p))     # out and back
        return Pose(scale_x=1.0 - 0.45 * turn, dx=0.03 * turn, dy=bob,
                    expression=expression, mouth_open=mouth)
    if beat == "expression_swap":
        pop = ease_out_back(min(1.0, p * 3.0))
        return Pose(dy=bob - 0.015 * pop, squash=0.10 * math.sin(math.pi * min(1.0, p * 3)),
                    expression=expression, mouth_open=mouth)
    if beat == "step_forward":
        step = ease_in_out(p)
        hop = abs(math.sin(math.pi * p * 2)) * 0.03   # two footfalls
        return Pose(dx=0.14 * step, dy=bob - hop,
                    squash=-0.08 * math.sin(math.pi * p * 4),
                    scale_x=1.0 + 0.06 * step, scale_y=1.0 + 0.06 * step,
                    expression=expression, mouth_open=mouth)
    if beat == "recoil":
        r = ease_out_back(min(1.0, p * 2.2)) * (1.0 - 0.35 * ease_in_out(max(0.0, p - 0.45) / 0.55)) \
            if p > 0.45 else ease_out_back(min(1.0, p * 2.2))
        return Pose(dx=-0.09 * r, dy=bob - 0.03 * r, rotation=7.0 * r,
                    squash=0.12 * r, expression="alarmed", mouth_open=max(mouth, 0.7 * r))
    if beat == "look_to_camera":
        look = ease_in_out(min(1.0, p * 1.8))
        return Pose(scale_x=0.72 + 0.28 * look, scale_y=1.0 + 0.04 * look,
                    dy=bob, expression=expression, mouth_open=mouth)
    # prop_lift
    lift = ease_in_out_back(min(1.0, p * 1.5))
    return Pose(dy=bob - 0.05 * lift, rotation=-3.0 * lift,
                squash=0.06 * math.sin(math.pi * min(1.0, p * 1.5)),
                expression=expression, mouth_open=mouth)

def draw_mouth(image: Image.Image, box, openness: float,
               fill=(70, 30, 30), lip=(150, 70, 70)) -> Image.Image:
    """Draw a mouth state inside ``box`` (x0,y0,x1,y1) on a copy.

    Closed = lip line; open = ellipse whose height tracks openness.
    Generic: works on a face sprite or a plain mouth patch region.
    """
    out = image.copy()
    d = ImageDraw.Draw(out, "RGBA")
    x0, y0, x1, y1 = box
    o = _clamp01(openness)
    cy = (y0 + y1) / 2
    half_h = max(1.0, (y1 - y0) / 2 * o)
    inset = (x1 - x0) * 0.18 * o
    if o < 0.08:
        d.line((x0, cy, x1, cy), fill=lip + (255,), width=max(1, int((y1 - y0) * 0.12)))
    else:
        d.ellipse((x0 + inset, cy - half_h, x1 - inset, cy + half_h),
                  fill=fill + (255,), outline=lip + (255,))
    return out

def apply_pose(sprite: Image.Image, pose: Pose, mouth_box=None) -> Image.Image:
    """Squash + scale (head-turn) + rotate a sprite per ``pose``."""
    img = sprite
    if mouth_box is not None:
        img = draw_mouth(img, mouth_box, pose.mouth_open)
    if pose.squash:
        img = squash_stretch(img, pose.squash)
    if pose.scale_x != 1.0 or pose.scale_y != 1.0:
        w, h = img.size
        img = img.resize((max(1, round(w * pose.scale_x)),
                          max(1, round(h * pose.scale_y))),
                         Image.Resampling.BILINEAR)
    if pose.rotation:
        img = img.rotate(pose.rotation, resample=Image.Resampling.BILINEAR,
                         expand=True)
    return img

def paste_sprite(canvas: Image.Image, sprite: Image.Image, center,
                 pose: Pose = Pose(), mouth_box=None) -> Image.Image:
    """Composite ``sprite`` at ``center`` (its un-posed centre), posed."""
    posed = apply_pose(sprite, pose, mouth_box=mouth_box)
    if posed.mode != "RGBA":
        posed = posed.convert("RGBA")
    w, h = sprite.size
    x = round(center[0] + pose.dx * w - posed.size[0] / 2)
    y = round(center[1] + pose.dy * h - posed.size[1] / 2)
    out = canvas.convert("RGBA") if canvas.mode != "RGBA" else canvas.copy()
    out.alpha_composite(posed, (x, y))
    return out.convert(canvas.mode) if canvas.mode in ("RGB", "L") else out


# -------------------------------------------------------------- particles
PARTICLE_KINDS = ("leaves", "rain", "dust", "sparkles", "diya_flicker")
_PARTICLE_DEFAULTS = {"leaves": 46, "rain": 140, "dust": 60,
                      "sparkles": 36, "diya_flicker": 14}

@dataclass
class ParticleSystem:
    """Deterministic seeded particles; positions are analytic in t, so
    any frame renders standalone (parallel frame rendering stays safe)."""
    kind: str
    size: tuple                      # (width, height) of the frame
    count: int = 0                   # 0 -> per-kind default, hard-capped
    seed: int = 7
    anchors: tuple = ()              # diya_flicker: fixed (x, y) flames
    _seeds: tuple = field(default=(), repr=False)

    def __post_init__(self):
        if self.kind not in PARTICLE_KINDS:
            raise ValueError(f"unknown particle kind {self.kind!r}")
        if self.count <= 0:
            self.count = _PARTICLE_DEFAULTS[self.kind]
        self.count = min(self.count, MAX_PARTICLES)
        if self.kind == "diya_flicker" and self.anchors:
            self.count = min(len(self.anchors), MAX_PARTICLES)
        rng = np.random.default_rng(self.seed)
        self._seeds = tuple(rng.random((self.count, 4)).tolist())

    def positions_at(self, t: float):
        """[(x, y, scale, alpha)] at time t; identical for identical t."""
        w, h = self.size
        out = []
        for i, (a, b, c, d) in enumerate(self._seeds):
            if self.kind == "leaves":
                fall = (b + t * (0.05 + 0.05 * c)) % 1.15 - 0.07
                x = (a + 0.05 * math.sin(t * (0.7 + c) + d * 6.28)
                     + t * 0.012) % 1.05 - 0.02
                out.append((x * w, fall * h, 0.6 + c, 0.55 + 0.45 * d))
            elif self.kind == "rain":
                y = (b + t * (0.55 + 0.4 * c)) % 1.1 - 0.05
                x = (a + y * 0.06) % 1.05 - 0.02
                out.append((x * w, y * h, 0.7 + 0.6 * c, 0.35 + 0.4 * d))
            elif self.kind in ("dust", "sparkles"):
                x = (a + 0.02 * math.sin(t * 0.4 + d * 6.28)) % 1.0
                y = (b - t * 0.008 * (0.5 + c)) % 1.0
                twinkle = 0.5 + 0.5 * math.sin(t * (1.5 + 2 * c) + d * 6.28)
                alpha = (0.12 + 0.25 * twinkle) if self.kind == "dust" \
                    else (0.25 + 0.75 * twinkle ** 3)
                out.append((x * w, y * h, 0.5 + c, alpha))
            else:  # diya_flicker: anchored flames, glow breathes
                ax, ay = self.anchors[i] if self.anchors else (a * w, (0.8 + 0.15 * b) * h)
                flicker = 0.75 + 0.25 * math.sin(t * 9.0 + d * 6.28) \
                    * math.sin(t * 3.7 + c * 6.28)
                out.append((ax + 1.5 * math.sin(t * 7.0 + d * 6.28), ay,
                            flicker, 0.55 + 0.45 * flicker))
        return out

    def draw(self, frame: Image.Image, t: float) -> Image.Image:
        out = frame.convert("RGBA") if frame.mode != "RGBA" else frame.copy()
        d = ImageDraw.Draw(out, "RGBA")
        unit = max(2.0, self.size[0] / 270.0)   # scale with resolution
        for i, (x, y, s, alpha) in enumerate(self.positions_at(t)):
            a = int(255 * _clamp01(alpha))
            if self.kind == "leaves":
                r = 2.8 * unit * s
                sway = math.sin(t * 2.0 + i) * r * 0.5
                d.ellipse((x - r, y - r * 0.45, x + r, y + r * 0.45),
                          fill=(86 + (i * 37) % 60, 130 + (i * 23) % 50, 52, a))
                d.line((x - r, y + sway * 0.2, x + r, y - sway * 0.2),
                       fill=(52, 92, 40, a), width=max(1, int(unit)))
            elif self.kind == "rain":
                ln = 13 * unit * s
                d.line((x, y, x - ln * 0.18, y + ln),
                       fill=(180, 205, 235, a), width=max(1, int(unit * 0.8)))
            elif self.kind == "dust":
                r = 1.6 * unit * s
                d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 238, 200, a))
            elif self.kind == "sparkles":
                r = 3.2 * unit * s
                d.line((x - r, y, x + r, y), fill=(255, 226, 150, a), width=max(1, int(unit)))
                d.line((x, y - r, x, y + r), fill=(255, 226, 150, a), width=max(1, int(unit)))
            else:  # diya glow: soft halo + hot core
                r = 10 * unit * s
                d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 170, 60, int(a * 0.10)))
                r2 = 3.4 * unit * s
                d.ellipse((x - r2, y - r2 * 1.5, x + r2, y + r2 * 0.6),
                          fill=(255, 196, 84, a))
                d.ellipse((x - r2 * 0.4, y - r2 * 0.9, x + r2 * 0.4, y),
                          fill=(255, 244, 200, a))
        return out.convert(frame.mode) if frame.mode in ("RGB", "L") else out


# ------------------------------------------------------------ transitions
TRANSITION_KINDS = ("cut", "fade", "slide", "zoom", "dissolve")  # planner kinds

def blend_transition(a: Image.Image, b: Image.Image, progress: float,
                     kind: str = "fade", *, seed: int = 7) -> Image.Image:
    """PIL blend compatible with transition_planner kinds. Endpoints are
    exact: progress 0 -> ``a``, 1 -> ``b`` (cut switches at 0.5)."""
    if kind not in TRANSITION_KINDS:
        raise ValueError(f"unknown transition {kind!r}")
    if a.size != b.size:
        raise ValueError("transition frames must share size")
    p = _clamp01(progress)
    if kind == "cut":
        return a if p < 0.5 else b
    if p == 0.0:
        return a
    if p == 1.0:
        return b
    w, h = a.size
    if kind == "fade":
        return Image.blend(a.convert("RGB"), b.convert("RGB"), ease_in_out(p))
    if kind == "dissolve":
        rng = np.random.default_rng(seed)
        mask = rng.random((h, w)) < ease_in_out(p)
        out = np.where(mask[..., None], np.asarray(b.convert("RGB")),
                       np.asarray(a.convert("RGB")))
        return Image.fromarray(out.astype(np.uint8), "RGB")
    if kind == "slide":
        shift = round(w * ease_in_out(p))
        out = a.convert("RGB").copy()
        out.paste(b.convert("RGB").crop((w - shift, 0, w, h)), (0, 0))
        out.paste(a.convert("RGB").crop((0, 0, w - shift, h)), (shift, 0))
        return out
    # zoom: b pushes in over a with alpha
    e = ease_out(p)
    scale = 0.82 + 0.18 * e
    zw, zh = max(1, round(w * scale)), max(1, round(h * scale))
    zoomed = b.convert("RGBA").resize((zw, zh), Image.Resampling.BILINEAR)
    alpha = zoomed.getchannel("A").point(lambda v: int(v * e))
    zoomed.putalpha(alpha)
    out = a.convert("RGBA")
    out.alpha_composite(zoomed, ((w - zw) // 2, (h - zh) // 2))
    return out.convert("RGB")


# ------------------------------------------------------------ fps strategy
@dataclass(frozen=True)
class FpsPlan:
    fps: int
    frames: int
    motion_blur_lite: bool
    est_render_s: float
    est_encode_s: float
    est_total_s: float
    reason: str

    def as_dict(self):
        return {"fps": self.fps, "frames": self.frames,
                "motion_blur_lite": self.motion_blur_lite,
                "est_render_s": round(self.est_render_s, 2),
                "est_encode_s": round(self.est_encode_s, 2),
                "est_total_s": round(self.est_total_s, 2),
                "reason": self.reason}

# Calibrated from benchmarks/animation_engine_synthetic.py: full-scene
# composite measured ~20 ms/frame at 540x960 (0.52 Mpx) on this VM;
# the animation increment over a static composite is roughly half of
# that, hence 18 ms/Mpx render. Encode: x264 veryfast ~4.4 ms/Mpx.
_MS_PER_MPX = {"render": 18.0, "encode": 4.4}

def estimate_cost(duration_s: float, fps: int, width: int = 1080,
                  height: int = 1920, *, motion_blur_lite: bool = False,
                  complexity: float = 1.0) -> dict:
    """Seconds estimate for render+encode; blur-lite costs +60% render."""
    frames = max(1, round(duration_s * fps))
    mpx = width * height / 1e6
    render = frames * _MS_PER_MPX["render"] * mpx * complexity / 1000.0
    if motion_blur_lite:
        render *= 1.6
    encode = frames * _MS_PER_MPX["encode"] * mpx / 1000.0
    return {"frames": frames, "render_s": render, "encode_s": encode,
            "total_s": render + encode}

def plan_fps(duration_s: float, *, width: int = 1080, height: int = 1920,
             encode_budget_s: float = 180.0, complexity: float = 1.0,
             prefer_smooth: bool = True) -> FpsPlan:
    """30 fps default (Shorts grammar + volume); 60 only when the whole
    render+encode fits the budget with headroom. Motion-blur-lite at 30
    reads smoother than bare 30 for fast moves and is far cheaper than 60."""
    c30 = estimate_cost(duration_s, 30, width, height,
                        motion_blur_lite=prefer_smooth, complexity=complexity)
    c60 = estimate_cost(duration_s, 60, width, height, complexity=complexity)
    if c60["total_s"] <= encode_budget_s * 0.55 and duration_s <= 20:
        return FpsPlan(60, c60["frames"], False, c60["render_s"],
                       c60["encode_s"], c60["total_s"],
                       "60fps fits budget with headroom; short clip")
    return FpsPlan(30, c30["frames"], prefer_smooth, c30["render_s"],
                   c30["encode_s"], c30["total_s"],
                   "30fps + motion-blur-lite: volume-safe default")

def frame_times(duration_s: float, fps: int):
    return [i / fps for i in range(max(1, round(duration_s * fps)))]

def motion_blur_lite(frames, weights=(0.25, 0.5, 0.25)) -> Image.Image:
    """Blend neighbouring sub-frames (sample at t-dt/2, t, t+dt/2)."""
    if not frames:
        raise ValueError("no frames to blend")
    if len(frames) == 1:
        return frames[0]
    w = list(weights)[:len(frames)]
    total = sum(w)
    acc = None
    for frame, weight in zip(frames, w):
        arr = np.asarray(frame.convert("RGB"), dtype=np.float32) * (weight / total)
        acc = arr if acc is None else acc + arr
    return Image.fromarray(np.clip(acc, 0, 255).astype(np.uint8), "RGB")


# ------------------------------------------------------------------- seam
def frame_hash(frame: Image.Image) -> str:
    return hashlib.sha256(frame.convert("RGB").tobytes()).hexdigest()[:16]

def animate_frame(frame: Image.Image, t: float, *, duration: float = 2.0,
                  move: str = "push_in", seed=0, particles=(),
                  warp: str = "linear", is_enabled=None) -> Image.Image:
    """The opt-in seam: camera + particles on a pre-caption frame.

    Disabled (default) returns the *identical* frame object -- wiring
    this in cannot change production output until ASTRA_ANIMATION=1.
    Any failure falls back to the untouched frame, never a canned scene.
    """
    if not (enabled() if is_enabled is None else is_enabled):
        return frame
    try:
        progress = time_warp(t / duration if duration > 0 else 0.0, warp)
        out = apply_camera(frame, camera_at(move, progress, seed=seed))
        for system in particles:
            out = system.draw(out, t)
        return out
    except Exception:
        return frame
