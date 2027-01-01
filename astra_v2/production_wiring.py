"""Opt-in production wiring: animation + variety + portfolio + Banyan.

Seams (all default-off, identity/no-op when flags unset):
- ``apply_production_animation``: studio_renderer pre-caption frame hook
  (ASTRA_ANIMATION=1 and/or ASTRA_VARIETY=1). Variety plan (style grade,
  camera move, acting beat) is derived deterministically from the shot's
  content identity; animation_engine applies camera/parallax/particles.
- ``split_parallax_layers``: cached band split of a frame into depth
  layers for composite_parallax (cache keyed by frame hash + bands).
- ``apply_acting``: acting/lip-flap seam for sprite paste sites.
- ``order_candidates_by_portfolio``: autonomy selection seam
  (ASTRA_PORTFOLIO=1). Stable reorder preferring candidates matching the
  next portfolio slot's pillar; never excludes, never approves.
- ``history_fields``: style/format/pillar/hook fields to persist in
  verified history so anti-repeat windows work in production.

Planning/animation grant no publishing approval: publisher_eligible is
always False here. Failures fall back to the untouched input.
"""
from __future__ import annotations

import hashlib
import os
from collections import OrderedDict

HISTORY_KEYS = ("style", "style_pack", "format", "creative_format",
                "pillar", "hook_type", "ending", "camera_move")

# Pillar -> candidate genre/format keywords (preference only, never a gate).
_PILLAR_KEYWORDS = {
    "banyan_story": ("fiction", "story", "banyan", "folk"),
    "what_if": ("what_if", "what-if", "science", "space"),
    "sounds_fake_facts": ("facts", "science", "india", "geography"),
    "guess_quiz": ("quiz", "puzzle", "brain"),
    "ranking_countdown": ("ranking", "countdown", "top"),
    "science_visualised": ("science", "space", "tech"),
    "comedy_skits": ("comedy", "fiction"),
    "how_it_works": ("how", "process", "tech", "science"),
    "india_wonders": ("india", "geography", "history"),
    "psychology_tricks": ("psychology", "mind"),
    "optical_visual_puzzles": ("puzzle", "optical", "visual"),
}


def _flag(name, env=None):
    source = os.environ if env is None else env
    try:
        return str(source.get(name, "0")).strip() == "1"
    except Exception:
        return False


def wiring_enabled(env=None):
    return _flag("ASTRA_ANIMATION", env) or _flag("ASTRA_VARIETY", env)


def shot_identity(shot, genre="", index=0):
    for key in ("content_id", "story_visual_seed", "visual_prompt",
                "visual", "headline"):
        value = shot.get(key) if isinstance(shot, dict) else None
        if value:
            return f"{value}:{index}"
    return f"{genre}:{index}"


def variety_plan_for_shot(shot, genre="", index=0, history=None, beats=7):
    from astra_v2.variety import plan_variety
    return plan_variety(shot_identity(shot, genre, index),
                        history=history, beats=max(3, beats))


# ------------------------------------------------------------ parallax split
_LAYER_CACHE = OrderedDict()
_LAYER_CACHE_MAX = 8


def split_parallax_layers(frame, bands=3, overscan=1.08):
    """Split frame into horizontal depth bands (far top -> near bottom),
    each overscanned so camera travel never exposes an edge. Cached by
    frame hash; returns list[animation_engine.Layer]."""
    from astra_v2.animation_engine import Layer, frame_hash
    bands = max(1, min(6, int(bands)))
    key = (frame_hash(frame), frame.size, bands, round(float(overscan), 3))
    cached = _LAYER_CACHE.get(key)
    if cached is not None:
        _LAYER_CACHE.move_to_end(key)
        return cached
    w, h = frame.size
    ow, oh = round(w * overscan), round(h * overscan)
    big = frame.convert("RGB").resize((ow, oh))
    layers = []
    for i in range(bands):
        top = round(oh * i / bands)
        bottom = round(oh * (i + 1) / bands)
        band = big.crop((0, top, ow, bottom)).convert("RGBA")
        # Feather band edges so parallax seams don't read as hard cuts.
        if bands > 1:
            alpha = band.getchannel("A")
            feather = max(1, band.size[1] // 12)
            px = alpha.load()
            for y in range(band.size[1]):
                edge = min(y, band.size[1] - 1 - y)
                if edge < feather:
                    a = round(255 * (edge + 1) / (feather + 1))
                    for x in range(band.size[0]):
                        if px[x, y] > a:
                            px[x, y] = a
            band.putalpha(alpha)
        depth = 0.15 + 0.7 * (i / max(1, bands - 1)) if bands > 1 else 0.5
        layers.append(Layer(image=band, depth=depth,
                            offset=(-(ow - w) // 2,
                                    round(h * i / bands) - (oh - h) // 2),
                            name=f"band{i}"))
    _LAYER_CACHE[key] = layers
    while len(_LAYER_CACHE) > _LAYER_CACHE_MAX:
        _LAYER_CACHE.popitem(last=False)
    return layers


def clear_layer_cache():
    _LAYER_CACHE.clear()


# ------------------------------------------------------------------- acting
def apply_acting(canvas, sprite, center, *, beat="idle_bob", t=0.0,
                 duration=2.0, envelope=None, expression="curious",
                 mouth_box=None, env=None):
    """Acting/lip-flap seam for sprite paste sites. Off -> plain paste
    semantics are the caller's; here off returns canvas untouched."""
    if not _flag("ASTRA_ANIMATION", env):
        return canvas
    try:
        from astra_v2.animation_engine import acting_pose, paste_sprite
        pose = acting_pose(beat, t, duration=duration, envelope=envelope,
                           expression=expression)
        return paste_sprite(canvas, sprite, center, pose=pose,
                            mouth_box=mouth_box)
    except Exception:
        return canvas


# ------------------------------------------------------------- frame wiring
def apply_production_animation(frame, shot, local_time, duration, *,
                               genre="", index=0, history=None, env=None):
    """Pre-caption hook. Identity (same object) when flags off."""
    if not wiring_enabled(env):
        return frame
    try:
        plan = variety_plan_for_shot(shot, genre, index, history)
        out = frame
        if _flag("ASTRA_VARIETY", env):
            from astra_v2.variety import apply_style_frame
            out = apply_style_frame(out, plan["style"])
            if out.size != frame.size:
                out = out.resize(frame.size)
            if out.mode != frame.mode:
                out = out.convert(frame.mode)
        if _flag("ASTRA_ANIMATION", env):
            from astra_v2 import animation_engine as anim
            move = plan["camera_moves"][min(index, len(plan["camera_moves"]) - 1)]
            warp = plan["speed_ramp"] if plan["speed_ramp"] in (
                "slowmo_reveal", "fast_escalation") else "linear"
            progress = anim.time_warp(
                local_time / duration if duration > 0 else 0.0, warp)
            camera = anim.camera_at(move, progress,
                                    seed=shot_identity(shot, genre, index))
            layers = split_parallax_layers(out, bands=plan["parallax_layers"])
            out = anim.composite_parallax(frame.size, layers, camera)
            kind = "leaves" if genre == "fiction" else "sparkles"
            out = anim.ParticleSystem(
                kind, frame.size,
                seed=int.from_bytes(hashlib.sha256(shot_identity(
                    shot, genre, index).encode()).digest()[:4], "big"),
            ).draw(out, local_time)
            if out.mode != frame.mode:
                out = out.convert(frame.mode)
        return out
    except Exception:
        return frame


# ---------------------------------------------------------- portfolio seam
def next_portfolio_slot(history=None, seed=0, uploads=7, env=None):
    """Next slot from the weekly plan, or None when portfolio is off."""
    from astra_v2.content_portfolio import plan_week, portfolio_enabled
    if not portfolio_enabled(env):
        return None
    hist = [r for r in (history or []) if isinstance(r, dict)]
    plan = plan_week(seed=seed, history=hist, uploads=uploads)
    return plan[len(hist) % len(plan)] if plan else None


def _candidate_score(story, slot):
    keywords = _PILLAR_KEYWORDS.get(slot["pillar"], ())
    haystack = " ".join(str(story.get(k) or "") for k in
                        ("genre", "creative_format", "format", "pillar",
                         "source", "title")).casefold()
    score = sum(1 for kw in keywords if kw in haystack)
    if story.get("pillar") == slot["pillar"]:
        score += 5
    return score


def order_candidates_by_portfolio(stories, history=None, seed=0, env=None):
    """Stable reorder preferring next-slot matches. Off -> identical list
    object order; never excludes or approves a candidate."""
    slot = next_portfolio_slot(history=history, seed=seed, env=env)
    if slot is None:
        return stories, None
    ordered = sorted(stories, key=lambda s: -_candidate_score(s, slot))
    for story in ordered:
        if _candidate_score(story, slot) > 0 and isinstance(story, dict):
            story.setdefault("pillar", slot["pillar"])
            story.setdefault("style_pack", slot["style_pack"])
            story.setdefault("hook_type", slot["hook_type"])
            story.setdefault("portfolio_format", slot["format"])
    return ordered, slot


# ------------------------------------------------------------------ history
def history_fields(source):
    """Extract persistable style/format/pillar/hook fields (present only)."""
    if not isinstance(source, dict):
        return {}
    out = {}
    for key in HISTORY_KEYS:
        value = source.get(key)
        if value:
            out[key] = value
    if "style" not in out and out.get("style_pack"):
        out["style"] = out["style_pack"]
    if "format" not in out and source.get("portfolio_format"):
        out["format"] = source["portfolio_format"]
    return out


def wiring_report(shot, genre="", index=0, history=None):
    plan = variety_plan_for_shot(shot, genre, index, history)
    return {"style": plan["style"], "format": plan["format"],
            "hook_type": plan["hook_type"], "ending": plan["ending"],
            "camera_moves": plan["camera_moves"],
            "publisher_eligible": False}
