"""Deterministic transition planner for Astra fiction beats (opt-in, ₹0).

Audit summary (base 9357ccf): fiction beats are joined by hard cuts today.

* ``studio_renderer.render_frame`` picks exactly one shot per frame
  (``index=next(i for i,s in enumerate(plan) if t<s['end'])``) and resets
  the beat-local clock ``u=t-s['start']``; there is no cross-beat blend.
* The only transition treatments are explicitly excluded for fiction:
  ``transition_layer``/``_micro_scene_transition`` run only when
  ``genre != 'fiction'``, as does the ink-dark cut blend at beat entry
  (they caused purple edge flashes; see ``astra_v2/fiction_visual_guard``).
* Pose/camera therefore reset at each cut: ``draw_story_frame(im, s, u)``
  and ``_apply_story_camera(im, s, u, duration)`` both restart from the
  beat-local clock, and ``_micro_scene_direction`` returns the shot
  unchanged for non-news genres.
* Encoding is a single rawvideo pipe (1080x1920@30) with no per-beat
  segment clips, so an ffmpeg ``xfade`` chain cannot be dropped in
  without first introducing segment rendering; blending whole
  ``render_frame`` output would also crossfade burned-in captions.

This module is therefore the planner + adapter seam, not a renderer
change. It is a pure function of beat metadata: same inputs, same plan,
no randomness, no I/O, no paid APIs. It is opt-in
(``ASTRA_FICTION_TRANSITIONS=1`` or ``enabled=True``); by default every
plan is the current behaviour -- a hard cut. Any invalid input also
falls back to a hard cut rather than raising into the render path.

Wiring point (future, separately validated): either (a) segment-render
each beat to a clip and join with :func:`build_xfade_chain`, or
(b) blend the pre-caption visual stage inside ``render_frame`` using
:func:`blend_alpha` for the first ``duration_frames`` of a beat, then
re-run ``fiction_visual_guard`` QA on blended frames before enabling.
Until then nothing in the production pipeline calls this module.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass

FPS_DEFAULT = 30
WIDTH, HEIGHT = 1080, 1920
ENV_FLAG = "ASTRA_FICTION_TRANSITIONS"

KINDS = ("cut", "fade", "slide", "zoom", "dissolve")
EASINGS = ("linear", "ease_in", "ease_out", "ease_in_out")

# Planner kind -> ffmpeg xfade transition name (verified against
# `ffmpeg -h filter=xfade`). "cut" has no xfade: segments just concat.
_XFADE = {"fade": "fadeblack", "slide": "slideleft",
          "zoom": "zoomin", "dissolve": "dissolve"}

_MAX_FRAMES = 18          # 0.6s at 30fps; longer reads as a stall in Shorts
_MIN_FRAMES = 3           # below this a blend is indistinguishable from a cut

_CALM = {"calm", "peaceful", "gentle", "sad", "melancholy", "tender",
         "hopeful", "warm", "quiet", "reflective"}
_TENSE = {"tense", "scary", "fearful", "angry", "danger", "panic",
          "urgent", "dark", "threatening", "suspense"}
_JOYFUL = {"joyful", "happy", "triumphant", "playful", "excited",
           "celebratory", "relieved"}


@dataclass(frozen=True)
class TransitionPlan:
    kind: str = "cut"
    duration_frames: int = 0
    easing: str = "linear"
    fps: int = FPS_DEFAULT
    reason: str = "hard_cut"

    @property
    def duration_seconds(self) -> float:
        return self.duration_frames / self.fps if self.fps else 0.0

    @property
    def xfade_name(self):
        return _XFADE.get(self.kind)

    def as_dict(self) -> dict:
        return {"kind": self.kind, "duration_frames": self.duration_frames,
                "duration_seconds": round(self.duration_seconds, 4),
                "easing": self.easing, "fps": self.fps,
                "xfade": self.xfade_name, "reason": self.reason}


def _cut(reason: str, fps: int = FPS_DEFAULT) -> TransitionPlan:
    return TransitionPlan("cut", 0, "linear", fps, reason)


def transitions_enabled(env=None) -> bool:
    """Opt-in flag; default off preserves current hard-cut behaviour."""
    source = os.environ if env is None else env
    try:
        return str(source.get(ENV_FLAG, "0")).strip() == "1"
    except Exception:
        return False


def _text(beat: dict, keys) -> str:
    for key in keys:
        value = beat.get(key)
        if isinstance(value, str) and value.strip():
            return " ".join(value.strip().lower().split())
    return ""


def _number(beat: dict, keys):
    for key in keys:
        value = beat.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) and math.isfinite(value):
            return float(value)
    return None


def _intensity(beat: dict):
    """(value, invalid): present-but-broken intensity must fall back,
    not be silently treated as missing."""
    for key in ("director_energy", "intensity", "energy"):
        if key in beat and beat[key] is not None:
            value = beat[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or not math.isfinite(value) or not 0.0 <= value <= 1.0:
                return None, True
            return float(value), False
    return None, False


def _mood_group(mood: str) -> str:
    if mood in _CALM:
        return "calm"
    if mood in _TENSE:
        return "tense"
    if mood in _JOYFUL:
        return "joyful"
    return ""


def _beat_frames(beat: dict, fps: int):
    seconds = _number(beat, ("duration", "duration_seconds"))
    if seconds is None:
        start, end = _number(beat, ("start",)), _number(beat, ("end",))
        if start is not None and end is not None and end > start:
            seconds = end - start
    if seconds is None or seconds <= 0:
        return None
    return int(round(seconds * fps))


def _time_skip(beat: dict) -> float:
    """Seconds skipped before this beat; 0 when none/unknown.

    Accepts a bool (treated as a major skip), a number of seconds, or a
    small vocabulary of labels. Anything else is ignored, not guessed.
    """
    for key in ("time_skip", "story_time_skip", "time_skip_seconds"):
        value = beat.get(key)
        if value is True:
            return 86400.0
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if math.isfinite(value) and value > 0:
                return float(value)
        if isinstance(value, str):
            label = value.strip().lower()
            return {"later": 3600.0, "next_day": 86400.0,
                    "next day": 86400.0, "years_later": 31557600.0,
                    "years later": 31557600.0}.get(label, 0.0)
    return 0.0


def plan_transition(prev, nxt, *, fps: int = FPS_DEFAULT,
                    enabled: bool = False) -> TransitionPlan:
    """Plan the join from beat ``prev`` to beat ``nxt``. Pure/deterministic.

    Never raises: disabled, malformed, or unusable input yields a hard
    cut, which is exactly today's rendering behaviour.
    """
    try:
        if not isinstance(fps, int) or isinstance(fps, bool) or fps <= 0:
            return _cut("fallback_invalid_fps")
        if not enabled:
            return _cut("disabled_opt_in", fps)
        if not isinstance(prev, dict) or not isinstance(nxt, dict):
            return _cut("fallback_invalid_beat", fps)

        prev_loc = _text(prev, ("story_environment", "scene_environment",
                                "scene_location", "location"))
        next_loc = _text(nxt, ("story_environment", "scene_environment",
                               "scene_location", "location"))
        location_change = bool(prev_loc and next_loc and prev_loc != next_loc)
        prev_mood = _mood_group(_text(prev, ("mood", "story_mood", "emotion")))
        next_mood = _mood_group(_text(nxt, ("mood", "story_mood", "emotion")))
        prev_int, prev_bad = _intensity(prev)
        next_int, next_bad = _intensity(nxt)
        if prev_bad or next_bad:
            return _cut("fallback_intensity_out_of_range", fps)
        role = _text(nxt, ("director_role", "story_beat", "role"))
        skip = _time_skip(nxt)

        # Rule order is the editorial grammar; first match wins.
        if skip >= 3600:
            kind, frames, easing, reason = "fade", 15, "ease_in_out", "major_time_skip"
        elif skip > 0:
            kind, frames, easing, reason = "dissolve", 12, "ease_in_out", "minor_time_skip"
        elif location_change and (next_int or 0) >= 0.85:
            kind, frames, easing, reason = "slide", 9, "ease_out", "location_change_high_intensity"
        elif location_change:
            kind, frames, easing, reason = "dissolve", 12, "ease_in_out", "location_change"
        elif prev_mood and next_mood and {prev_mood, next_mood} == {"calm", "tense"}:
            kind, frames, easing, reason = "zoom", 10, "ease_in", "mood_contrast"
        elif next_int is not None and prev_int is not None \
                and next_int - prev_int >= 0.35:
            return _cut("intensity_spike_action_cut", fps)
        elif role in {"resolution", "outlook"} and (next_int is None or next_int <= 0.6):
            kind, frames, easing, reason = "fade", 12, "ease_in_out", "calm_resolution"
        elif prev_loc and prev_loc == next_loc:
            # Same place: a short dissolve softens the pose/camera reset
            # without implying a scene change.
            kind, frames, easing, reason = "dissolve", 6, "ease_in_out", "same_location_continuity"
        else:
            return _cut("no_transition_signal", fps)

        # Scale the 30fps frame counts to the requested rate, then cap so
        # a transition never eats more than a third of either beat.
        frames = int(round(frames * fps / FPS_DEFAULT))
        frames = max(_MIN_FRAMES, min(_MAX_FRAMES * fps // FPS_DEFAULT, frames))
        caps = [f // 3 for f in (_beat_frames(prev, fps),
                                 _beat_frames(nxt, fps)) if f]
        if caps:
            frames = min(frames, min(caps))
        if frames < _MIN_FRAMES:
            return _cut("fallback_beat_too_short", fps)
        return TransitionPlan(kind, frames, easing, fps, reason)
    except Exception:
        return _cut("fallback_unexpected_input")


def plan_sequence(beats, *, fps: int = FPS_DEFAULT, enabled: bool = False):
    """One plan per adjacent beat pair (``len(beats) - 1`` plans)."""
    if not isinstance(beats, (list, tuple)) or len(beats) < 2:
        return []
    return [plan_transition(beats[i], beats[i + 1], fps=fps, enabled=enabled)
            for i in range(len(beats) - 1)]


def annotate_plan(beats, *, fps: int = FPS_DEFAULT, enabled: bool = False):
    """Integration seam: copies of beats with ``transition_in`` metadata.

    Disabled (default) returns plain copies -- byte-for-byte the current
    shot contract. Enabled adds the plan dict to beats 2..n only; the
    renderer may ignore the key until a blend/xfade stage is validated.
    """
    if not isinstance(beats, (list, tuple)):
        return []
    copies = [dict(b) if isinstance(b, dict) else b for b in beats]
    if not enabled:
        return copies
    for beat, plan in zip(copies[1:], plan_sequence(beats, fps=fps, enabled=True)):
        if isinstance(beat, dict):
            beat["transition_in"] = plan.as_dict()
    return copies


def apply_easing(easing: str, progress: float) -> float:
    """Eased 0..1 progress for a PIL-stage blend seam. Clamps input."""
    try:
        p = min(1.0, max(0.0, float(progress)))
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(p):
        return 0.0
    if easing == "ease_in":
        return p * p
    if easing == "ease_out":
        return 1.0 - (1.0 - p) ** 2
    if easing == "ease_in_out":
        return p * p * (3.0 - 2.0 * p)
    return p


def blend_alpha(plan: TransitionPlan, frame_index: int) -> float:
    """Alpha of the incoming beat at ``frame_index`` into the transition."""
    if not isinstance(plan, TransitionPlan) or plan.kind == "cut" \
            or plan.duration_frames <= 0:
        return 1.0
    if not isinstance(frame_index, int) or isinstance(frame_index, bool):
        return 1.0
    progress = (frame_index + 1) / plan.duration_frames
    return apply_easing(plan.easing, progress)


def _fmt(seconds: float) -> str:
    return f"{seconds:.4f}".rstrip("0").rstrip(".") or "0"


def xfade_filter(plan: TransitionPlan, offset_seconds: float):
    """ffmpeg ``xfade`` filter string for one join, or None for a cut.

    ``offset_seconds`` is where the transition starts on the output
    timeline. Returns None (caller concatenates / hard-cuts) on any
    invalid plan or offset. Note xfade has no easing parameter; the
    plan's easing applies to the PIL blend seam, xfade uses its own
    built-in curve.
    """
    if not isinstance(plan, TransitionPlan) or plan.xfade_name is None:
        return None
    if plan.duration_frames < _MIN_FRAMES or plan.fps <= 0:
        return None
    if isinstance(offset_seconds, bool) \
            or not isinstance(offset_seconds, (int, float)) \
            or not math.isfinite(offset_seconds) or offset_seconds < 0:
        return None
    return (f"xfade=transition={plan.xfade_name}"
            f":duration={_fmt(plan.duration_seconds)}"
            f":offset={_fmt(float(offset_seconds))}")


def build_xfade_chain(segment_durations, plans):
    """Filtergraph joining segment clips ``[0:v]..[n-1:v]`` -> ``[vout]``.

    ``plans[i]`` joins segment i to i+1; cuts are joined with a
    one-frame ``fade`` xfade so a single chain stays valid (a literal
    zero-duration xfade truncates the stream in ffmpeg; one frame at
    30fps is visually a hard cut). Returns None on any invalid input:
    wrong lengths, non-positive durations, or a segment too short to
    contain its adjacent overlaps. All segments must share size/fps/
    timebase (1080x1920@30 for Astra Shorts) -- xfade requires it.
    """
    try:
        durations = [float(d) for d in segment_durations]
        plans = list(plans)
    except (TypeError, ValueError):
        return None
    if len(durations) < 2 or len(plans) != len(durations) - 1:
        return None
    if any(not math.isfinite(d) or d <= 0 for d in durations):
        return None
    if any(not isinstance(p, TransitionPlan) for p in plans):
        return None
    overlaps = [p.duration_seconds if p.kind != "cut"
                else 1.0 / p.fps for p in plans]
    for i, duration in enumerate(durations):
        adjacent = (overlaps[i - 1] if i else 0.0) + \
                   (overlaps[i] if i < len(overlaps) else 0.0)
        if duration <= adjacent:
            return None
    parts, label, elapsed = [], "[0:v]", durations[0]
    for i, plan in enumerate(plans):
        offset = elapsed - overlaps[i]
        filt = xfade_filter(plan, offset) or \
            f"xfade=transition=fade:duration={_fmt(overlaps[i])}" \
            f":offset={_fmt(offset)}"
        out = "[vout]" if i == len(plans) - 1 else f"[vx{i}]"
        parts.append(f"{label}[{i + 1}:v]{filt}{out}")
        label, elapsed = out, elapsed + durations[i + 1] - overlaps[i]
    return ";".join(parts)
