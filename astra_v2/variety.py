"""Anti-monotony variety system: style, animation and story rotation.

Lokesh feedback (2027-01-01): "Shorts are boring same story, style and
animation". Audit evidence: authored art direction is dominated by one
"cinematic storybook frame" style, camera motion is a single opt-in tiny
zoom, and story_history titles repeat a small vocabulary
(vanishing/silent/unseen/missing...) with duplicate titles.

This module is a planner + QA seam, not a renderer replacement:
- ``plan_variety(content_id, history)`` deterministically picks a visual
  style pack, animation plan and story-format guard values for one video,
  honouring anti-repeat windows against recent uploads.
- ``apply_style_frame`` / ``camera_frame`` are PIL adapters an existing
  renderer can call per frame (palette grade, halftone/paper/neon looks,
  push-in/pan/parallax/shake/whip crops). Opt-in: nothing changes unless
  a caller asks. ``ASTRA_VARIETY=1`` gates ``enabled()``.
- ``score_batch`` grades a batch of planned videos and warns/fails on
  monotony so a queue can be rebalanced before rendering.

Determinism: same content_id + same history -> same plan (reproducible
renders); different content_id -> rotated choices. No publishing
approval is ever granted here (``publisher_eligible`` is always False).
"""
from __future__ import annotations

import hashlib
import math
import os
from dataclasses import dataclass, field

try:
    from PIL import Image, ImageEnhance, ImageOps
except Exception:  # pragma: no cover - PIL is a project dependency
    Image = None


def enabled() -> bool:
    return os.getenv("ASTRA_VARIETY", "0") == "1"


# ---------------------------------------------------------------- styles
@dataclass(frozen=True)
class StylePack:
    name: str
    palette: tuple          # (bg, mid, accent, ink) hex colours
    background: str         # renderer background treatment key
    character: str          # character rendering treatment key
    grade: dict = field(default_factory=dict)  # PIL grade parameters
    prompt_suffix: str = ""  # for AI-image lanes; keeps cast, changes look


STYLE_PACKS = (
    StylePack("flat_vector", ("#F4E9D8", "#2E7D6B", "#E4572E", "#1D2731"),
              "flat_shapes", "bold_outline_flat_fill",
              {"saturation": 1.15, "contrast": 1.05, "posterize": 5},
              "flat vector illustration, bold outlines, limited palette"),
    StylePack("paper_cut", ("#EFE6DA", "#8A5A44", "#D9A441", "#3B2A20"),
              "layered_paper", "cutout_silhouette_layers",
              {"saturation": 0.85, "contrast": 1.02, "posterize": 4},
              "layered paper-cut collage, torn edges, soft shadows"),
    StylePack("neon_night", ("#0B1026", "#243B8F", "#22D3EE", "#F0F4FF"),
              "dark_gradient_glow", "rim_light_silhouette",
              {"saturation": 1.35, "contrast": 1.18, "brightness": 0.92},
              "neon night scene, cyan rim light, deep blue shadows"),
    StylePack("watercolour", ("#F7F1E3", "#7FA8A0", "#C96F4A", "#33424F"),
              "wash_texture", "soft_edge_painted",
              {"saturation": 0.8, "contrast": 0.94, "brightness": 1.04},
              "loose watercolour storybook, visible pigment washes"),
    StylePack("comic_halftone", ("#FFF3D6", "#2B50AA", "#E63946", "#141414"),
              "halftone_dots", "inked_comic",
              {"saturation": 1.25, "contrast": 1.22, "posterize": 3, "halftone": True},
              "retro comic panel, halftone dots, heavy ink outlines"),
    StylePack("minimal_silhouette", ("#E8E3D9", "#5B6770", "#C8553D", "#101418"),
              "negative_space", "single_colour_silhouette",
              {"saturation": 0.35, "contrast": 1.25, "posterize": 2},
              "minimal silhouette against negative space, one accent colour"),
    StylePack("retro_poster", ("#EAD9B0", "#38618C", "#C0392B", "#2C2C34"),
              "screenprint_bands", "posterised_figures",
              {"saturation": 1.05, "contrast": 1.12, "posterize": 4, "warm": True},
              "1970s screenprint poster, flat colour bands, grain"),
    StylePack("storybook_3d", ("#DCEBF5", "#5B8C5A", "#F2B705", "#263238"),
              "soft_depth_scene", "rounded_3d_character",
              {"saturation": 1.1, "contrast": 1.03, "brightness": 1.02},
              "soft rounded 3D storybook render, warm key light"),
)
STYLE_BY_NAME = {p.name: p for p in STYLE_PACKS}

CAMERA_MOVES = ("push_in", "pull_back", "pan_left", "pan_right",
                "parallax_drift", "shake_reveal", "whip_cliffhanger",
                "orbit_arc", "crane_up", "static_hold")
ACTING_BEATS = ("idle_bob", "gesture_point", "head_turn", "expression_swap",
                "step_forward", "recoil", "look_to_camera", "prop_lift")
EXPRESSIONS = ("curious", "alarmed", "determined", "joyful", "suspicious",
               "relieved", "awestruck", "mischievous")
STORY_FORMATS = ("mystery", "what_if", "quiz_story", "moral_twist",
                 "horror_lite", "comedy", "sounds_fake", "ranking")
HOOK_TYPES = ("statement_shock", "mid_action", "object_closeup",
              "countdown", "wrong_assumption", "sound_first",
              "choice_dilemma", "impossible_image")
ENDING_TYPES = ("cliffhanger", "payoff_twist", "loop_back", "choice_prompt",
                "emotional_payoff", "comic_button")


def _seed(*parts) -> int:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:8], "big")


def _pick(options, seed, banned):
    """Seeded pick avoiding banned values when any alternative exists."""
    allowed = [o for o in options if o not in banned] or list(options)
    return allowed[seed % len(allowed)]


def _recent(history, key, window):
    vals = [h.get(key) for h in (history or []) if isinstance(h, dict)]
    return {v for v in vals[-window:] if v}


def plan_variety(content_id, history=None, *, style_window=3,
                 format_window=2, hook_window=2, ending_window=2,
                 beats=7):
    """Deterministic variety plan for one video.

    ``history`` is recent uploads oldest->newest, dicts with optional
    style/format/hook_type/ending keys. Anti-repeat windows ban the most
    recent values so consecutive uploads visibly differ.
    """
    if not content_id or not isinstance(content_id, str):
        raise ValueError("content_id required")
    if beats < 3:
        raise ValueError("beats >= 3")
    s = _seed("variety", content_id)
    style = _pick([p.name for p in STYLE_PACKS], s,
                  _recent(history, "style", style_window))
    fmt = _pick(STORY_FORMATS, _seed(s, "format"),
                _recent(history, "format", format_window))
    hook = _pick(HOOK_TYPES, _seed(s, "hook"),
                 _recent(history, "hook_type", hook_window))
    ending = _pick(ENDING_TYPES, _seed(s, "ending"),
                   _recent(history, "ending", ending_window))

    # Animation plan: a different camera move per beat, no immediate
    # repeats; reveal/cliffhanger beats get their signature moves.
    moves, acting, expressions = [], [], []
    # signature moves are reserved for their beats; middle beats avoid them
    middle_moves = tuple(m for m in CAMERA_MOVES
                         if m not in ("shake_reveal", "whip_cliffhanger"))
    for i in range(beats):
        if i == 0:
            move = _pick(("push_in", "whip_cliffhanger", "crane_up"),
                         _seed(s, "open"), set())
        elif i == beats - 1:
            move = "whip_cliffhanger" if ending == "cliffhanger" else \
                _pick(("pull_back", "orbit_arc", "static_hold"),
                      _seed(s, "close"), set())
        elif i == beats - 2:
            move = "shake_reveal"
        else:
            move = _pick(middle_moves, _seed(s, "cam", i),
                         {moves[-1]} if moves else set())
        moves.append(move)
        acting.append(_pick(ACTING_BEATS, _seed(s, "act", i),
                            {acting[-1]} if acting else set()))
        expressions.append(_pick(EXPRESSIONS, _seed(s, "expr", i),
                                 {expressions[-1]} if expressions else set()))
    return {
        "content_id": content_id,
        "style": style,
        "style_pack": STYLE_BY_NAME[style],
        "format": fmt,
        "hook_type": hook,
        "ending": ending,
        "camera_moves": moves,
        "acting_beats": acting,
        "expressions": expressions,
        "parallax_layers": 2 + (s % 3),          # 2-4 depth layers
        "speed_ramp": ("none", "slowmo_reveal", "fast_escalation")[s % 3],
        "publisher_eligible": False,
    }


# ------------------------------------------------------------- PIL seam
def apply_style_frame(frame, style_name):
    """Apply a style pack's colour grade to a PIL frame (new image)."""
    if Image is None:
        raise RuntimeError("Pillow unavailable")
    pack = STYLE_BY_NAME.get(style_name)
    if pack is None:
        raise ValueError(f"unknown style {style_name!r}")
    img = frame.convert("RGB")
    g = pack.grade
    if g.get("posterize"):
        img = ImageOps.posterize(img, int(g["posterize"]))
    if g.get("saturation"):
        img = ImageEnhance.Color(img).enhance(float(g["saturation"]))
    if g.get("contrast"):
        img = ImageEnhance.Contrast(img).enhance(float(g["contrast"]))
    if g.get("brightness"):
        img = ImageEnhance.Brightness(img).enhance(float(g["brightness"]))
    if g.get("warm"):
        r, gg, b = img.split()
        img = Image.merge("RGB", (r.point(lambda v: min(255, int(v * 1.08))),
                                  gg, b.point(lambda v: int(v * 0.9))))
    if g.get("halftone"):
        small = img.resize((max(8, img.width // 6), max(8, img.height // 6)),
                           Image.Resampling.BILINEAR)
        img = small.resize(img.size, Image.Resampling.NEAREST)
    return img


def camera_frame(frame, move, t, *, duration=7.0, parallax_layers=3):
    """Crop-based camera move on a PIL frame at time t (seconds).

    Renderer seam: call per frame with the beat's planned move. Crops a
    moving window from a slightly upscaled frame so no edge pixels are
    invented. ``parallax_drift`` additionally offsets a foreground band
    at a different rate to fake depth layers.
    """
    if Image is None:
        raise RuntimeError("Pillow unavailable")
    if move not in CAMERA_MOVES:
        raise ValueError(f"unknown camera move {move!r}")
    if duration <= 0 or not math.isfinite(t):
        raise ValueError("invalid time")
    p = min(1.0, max(0.0, t / duration))
    ease = p * p * (3 - 2 * p)  # smoothstep
    w, h = frame.size
    zoom = {"push_in": 1.0 + 0.18 * ease, "pull_back": 1.18 - 0.18 * ease,
            "whip_cliffhanger": 1.0 + 0.30 * (p ** 3),
            "shake_reveal": 1.12, "orbit_arc": 1.10,
            "crane_up": 1.08, "parallax_drift": 1.10}.get(move, 1.08)
    big = frame.resize((math.ceil(w * zoom), math.ceil(h * zoom)),
                       Image.Resampling.BILINEAR)
    max_x, max_y = big.width - w, big.height - h
    cx = cy = 0.5
    if move == "pan_left":
        cx = 1.0 - ease
    elif move == "pan_right":
        cx = ease
    elif move == "crane_up":
        cy = 1.0 - ease
    elif move == "orbit_arc":
        cx = 0.5 + 0.5 * math.sin(ease * math.pi)
        cy = 0.5 - 0.3 * math.sin(ease * math.pi)
    elif move == "parallax_drift":
        cx = ease
    elif move == "shake_reveal":
        cx = 0.5 + 0.06 * math.sin(t * 40) * (1 - p)
        cy = 0.5 + 0.04 * math.cos(t * 47) * (1 - p)
    left = int(max_x * min(1.0, max(0.0, cx)))
    top = int(max_y * min(1.0, max(0.0, cy)))
    out = big.crop((left, top, left + w, top + h))
    if move == "parallax_drift" and parallax_layers >= 2:
        # Foreground band (bottom quarter) drifts faster: depth cue.
        band_h = h // 4
        shift = int((ease - 0.5) * w * 0.04 * parallax_layers)
        band = out.crop((0, h - band_h, w, h))
        canvas = out.copy()
        canvas.paste(band, (shift, h - band_h))
        out = canvas
    return out


# ------------------------------------------------------------ batch QA
def score_batch(plans):
    """Monotony score for a batch of variety plans (dicts or plan dicts).

    Returns verdict pass/warn/fail with reasons. Fail = same style or
    format dominates (>50% of batch) or consecutive repeats of style;
    warn = low distinct counts. Report-only: grants no approval.
    """
    plans = list(plans or [])
    if not plans:
        return {"verdict": "fail", "reasons": ["empty batch"],
                "publisher_eligible": False}
    def vals(key):
        return [p.get(key) for p in plans if isinstance(p, dict) and p.get(key)]
    reasons, verdict = [], "pass"
    for key in ("style", "format", "hook_type", "ending"):
        v = vals(key)
        if not v:
            continue
        distinct = len(set(v))
        top = max(v.count(x) for x in set(v)) / len(v)
        if len(v) >= 4 and top > 0.5:
            verdict = "fail"
            reasons.append(f"{key} dominated by one value ({top:.0%})")
        elif len(v) >= 6 and distinct < 3:
            if verdict == "pass":
                verdict = "warn"
            reasons.append(f"only {distinct} distinct {key} values in {len(v)}")
    styles = vals("style")
    repeats = sum(1 for a, b in zip(styles, styles[1:]) if a == b)
    if repeats:
        verdict = "fail"
        reasons.append(f"{repeats} consecutive same-style upload(s)")
    moves = [m for p in plans if isinstance(p, dict)
             for m in p.get("camera_moves", [])]
    if moves and len(set(moves)) < 4 and len(moves) >= 14:
        if verdict == "pass":
            verdict = "warn"
        reasons.append(f"only {len(set(moves))} distinct camera moves")
    return {"verdict": verdict, "reasons": reasons,
            "distinct_styles": len(set(styles)),
            "distinct_formats": len(set(vals("format"))),
            "batch_size": len(plans), "publisher_eligible": False}


def plan_batch(content_ids, history=None, **kw):
    """Plan a batch sequentially, feeding each plan into anti-repeat history."""
    hist = list(history or [])
    plans = []
    for cid in content_ids:
        plan = plan_variety(cid, hist, **kw)
        plans.append(plan)
        hist.append({"style": plan["style"], "format": plan["format"],
                     "hook_type": plan["hook_type"], "ending": plan["ending"]})
    return plans
