"""Beat authoring brief + validation, wired to the duration planner.

Production Shorts on 2027-01-02 shipped as 4 beats x ~2.1s.  The
duration planner (``short_duration_plan``) already computes how many
*additional* beats honest 45-60s needs and what role each slot plays.
This module is the next wiring step, still report-only:

- ``authoring_brief(beats)`` turns the duration plan into per-slot
  authoring instructions: role, target seconds, narration word budget
  for that slot, and the motion/originality requirements an authored
  beat must meet.  Existing beats keep their slots; added slots are
  marked ``must_be_new_story``.
- ``validate_authored_beats(beats)`` checks a candidate beat list
  (e.g. freshly generated story beats) against the plan *before*
  render: beat count reaches the band, total duration in band, each
  beat carries narration within its word budget, no beat repeats or
  near-repeats another (normalised-token overlap), roles follow
  hook -> ... -> cliffhanger/payoff order when supplied, and every
  beat declares a real-motion cue rather than a static hold.

It never renders, uploads, approves or sets ``publisher_eligible``;
the live publisher and quota/copyright/originality gates are
untouched.  Invalid input fails closed with named reasons, so a
generation loop can retry authoring instead of rendering padding.
"""

from __future__ import annotations

import math
import re

from astra_v2.short_duration_plan import (
    IDEAL_BEAT_SECONDS,
    WORDS_PER_SECOND,
    plan_short_duration,
)

# A beat whose narration tokens overlap another beat's by at least
# this Jaccard ratio is a repeat, not new story information.
MAX_TOKEN_OVERLAP = 0.6
# Motion cues that describe a held still, not animation.
_STATIC_CUES = {"", "static", "still", "hold", "zoom", "slow_zoom",
                "pan", "ken_burns", "none"}
_WORD = re.compile(r"[a-z0-9']+")


def _tokens(text) -> set[str]:
    if not isinstance(text, str):
        return set()
    return set(_WORD.findall(text.lower()))


def _beat_text(beat) -> str:
    if isinstance(beat, dict):
        for key in ("narration", "text", "script", "line"):
            if isinstance(beat.get(key), str):
                return beat[key]
    return ""


def authoring_brief(beats) -> dict:
    """Per-slot authoring instructions from the duration plan."""
    plan = plan_short_duration(beats)
    brief = {
        "report_only": True,
        "publisher_eligible": False,
        "plan": plan,
        "slots": [],
    }
    if not plan.get("plan_ready"):
        brief["brief_ready"] = False
        brief["reasons"] = plan.get("reasons", ["plan_not_ready"])
        return brief
    if plan["verdict"] == "over_target":
        brief["brief_ready"] = False
        brief["reasons"] = ["trim_or_merge_beats_to_band"]
        return brief

    roles = plan.get("role_slots") or []
    recorded = plan["recorded_beats"]
    words = max(1, round(IDEAL_BEAT_SECONDS * WORDS_PER_SECOND))
    for index, role in enumerate(roles):
        existing = index < recorded
        brief["slots"].append({
            "index": index,
            "role": role,
            "existing": existing,
            "must_be_new_story": not existing,
            "target_seconds": IDEAL_BEAT_SECONDS,
            "narration_word_budget": words,
            "requirements": [
                "new_story_information_not_repeat",
                "real_motion_not_near_static",
                "narration_within_word_budget",
                "captions_70pct_transparent_background",
            ] + (["hook_within_first_2_seconds"] if role == "hook"
                 else []),
        })
    brief["brief_ready"] = True
    brief["additional_beats_needed"] = plan.get(
        "additional_beats_needed", 0)
    brief["reasons"] = []
    return brief


def validate_authored_beats(beats) -> dict:
    """Fail-closed check of candidate beats against the 45-60s plan."""
    result = {
        "report_only": True,
        "publisher_eligible": False,
        "ready_for_render_review": False,
        "reasons": [],
    }
    if not isinstance(beats, (list, tuple)) or not beats:
        result["reasons"] = ["no_beats_recorded"]
        return result

    plan = plan_short_duration(beats)
    result["plan"] = plan
    reasons: list[str] = []
    if not plan.get("plan_ready"):
        reasons.extend(plan.get("reasons", ["plan_not_ready"]))
    elif plan["verdict"] != "in_band":
        reasons.append(f"duration_{plan['verdict']}")

    roles = plan.get("role_slots") or []
    token_sets = []
    for index, beat in enumerate(beats):
        if not isinstance(beat, dict):
            reasons.append(f"beat_{index}_not_a_mapping")
            token_sets.append(set())
            continue
        text = _beat_text(beat)
        tokens = _tokens(text)
        token_sets.append(tokens)
        duration = beat.get("duration")
        if isinstance(duration, (int, float)) \
                and not isinstance(duration, bool) \
                and math.isfinite(duration) and duration > 0:
            budget = duration * WORDS_PER_SECOND
            word_count = len(_WORD.findall(text.lower()))
            if not text.strip():
                reasons.append(f"beat_{index}_narration_missing")
            elif word_count > budget * 1.5:
                reasons.append(f"beat_{index}_narration_over_budget")
        cue = str(beat.get("motion", "")).strip().lower()
        if cue in _STATIC_CUES:
            reasons.append(f"beat_{index}_motion_missing_or_static")
        role = beat.get("role")
        if role is not None and index < len(roles) \
                and role != roles[index]:
            reasons.append(f"beat_{index}_role_out_of_order")

    for i in range(len(token_sets)):
        for j in range(i + 1, len(token_sets)):
            a, b = token_sets[i], token_sets[j]
            if a and b and len(a & b) / len(a | b) >= MAX_TOKEN_OVERLAP:
                reasons.append(f"beats_{i}_{j}_near_duplicate")

    result["reasons"] = sorted(set(reasons))
    result["ready_for_render_review"] = not result["reasons"]
    return result
