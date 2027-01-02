"""Report-only Short duration planner: honest beats, never padding.

Production Shorts on 2027-01-02 repeatedly shipped as 4 story beats of
~2.1s (~8.4s of beats), far under the agreed 45-60s experiment band.
Stretching those same beats to 45s would be padding -- slower zooms on
near-static frames, exactly the sameness viewers already complained
about.  This planner therefore answers, from recorded beats only:

- where the current beat sum sits against the 45-60s band,
- the longest honest duration the existing beats can reach (each beat
  may stretch at most ``max_stretch`` and never past
  ``max_beat_seconds``),
- how many *additional* story beats are needed to reach the band at an
  ideal beat length, and what narrative role each added slot should
  play (hook first, cliffhanger/payoff last, escalation between),
- the narration word budget the band implies, so added beats carry
  new spoken story rather than silence.

It is pure and report-only: it never mutates beats, never renders,
never uploads, never approves and never sets ``publisher_eligible``.
Invalid input fails closed (``plan_ready`` False with named reasons).
Wiring the plan into generation is a separate, tested step; the live
publisher and all quota/copyright/originality gates are untouched.
"""

from __future__ import annotations

import math

TARGET_SECONDS = (45.0, 60.0)
IDEAL_BEAT_SECONDS = 4.5
MAX_BEAT_SECONDS = 6.0
MAX_STRETCH = 1.5
WORDS_PER_SECOND = 2.5  # calm narration pace; budget only, not a script

# Narrative roles for a planned Short, in order.  Middle slots repeat
# "escalation" so any beat count keeps hook first and payoff last.
_FIRST_ROLES = ("hook", "setup", "complication")
_LAST_ROLES = ("turn", "cliffhanger_or_payoff")


def _beat_durations(beats) -> tuple[list[float], list[str]]:
    """Extract positive numeric durations; anything else is a reason."""
    if not isinstance(beats, (list, tuple)) or not beats:
        return [], ["no_beats_recorded"]
    durations, reasons = [], []
    for index, beat in enumerate(beats):
        value = beat.get("duration") if isinstance(beat, dict) else beat
        if (not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(value) or value <= 0):
            reasons.append(f"beat_{index}_duration_invalid")
        else:
            durations.append(float(value))
    return durations, reasons


def _role_slots(count: int) -> list[str]:
    if count <= len(_FIRST_ROLES):
        return list(_FIRST_ROLES[:count])
    middle = ["escalation"] * max(
        0, count - len(_FIRST_ROLES) - len(_LAST_ROLES))
    return list(_FIRST_ROLES) + middle + list(_LAST_ROLES)


def plan_short_duration(beats, *, target_seconds=TARGET_SECONDS,
                        ideal_beat_seconds=IDEAL_BEAT_SECONDS,
                        max_beat_seconds=MAX_BEAT_SECONDS,
                        max_stretch=MAX_STRETCH,
                        words_per_second=WORDS_PER_SECOND) -> dict:
    """Plan how recorded beats reach the target band without padding."""
    low, high = float(target_seconds[0]), float(target_seconds[1])
    durations, reasons = _beat_durations(beats)
    base = {
        "report_only": True,
        "publisher_eligible": False,
        "target_seconds": [low, high],
        "recorded_beats": len(durations),
        "beat_seconds": round(sum(durations), 2),
        "narration_word_budget": [int(low * words_per_second),
                                  int(high * words_per_second)],
        "padding_rejected": True,
    }
    if reasons or not durations:
        return {**base, "plan_ready": False, "verdict": "invalid",
                "reasons": reasons or ["no_beats_recorded"]}
    if not (0 < low < high and ideal_beat_seconds > 0
            and max_beat_seconds >= ideal_beat_seconds
            and max_stretch >= 1.0):
        return {**base, "plan_ready": False, "verdict": "invalid",
                "reasons": ["planner_parameters_invalid"]}

    total = sum(durations)
    # Longest honest cut from existing beats alone: limited stretch,
    # capped per beat.  Anything beyond this needs new story, not
    # slower frames.
    honest_max = sum(min(d * max_stretch, max_beat_seconds)
                     for d in durations)
    if total > high:
        return {**base, "plan_ready": True, "verdict": "over_target",
                "honest_max_seconds": round(honest_max, 2),
                "trim_seconds": round(total - high, 2),
                "additional_beats_needed": 0,
                "reasons": ["trim_or_merge_beats_to_band"]}
    if total >= low:
        return {**base, "plan_ready": True, "verdict": "in_band",
                "honest_max_seconds": round(honest_max, 2),
                "additional_beats_needed": 0,
                "role_slots": _role_slots(len(durations)),
                "reasons": []}

    shortfall = low - honest_max
    additional = (math.ceil(shortfall / ideal_beat_seconds)
                  if shortfall > 0 else 0)
    planned_beats = len(durations) + additional
    planned_seconds = honest_max + additional * ideal_beat_seconds
    return {
        **base,
        "plan_ready": True,
        "verdict": "under_target",
        "honest_max_seconds": round(honest_max, 2),
        "stretch_alone_reaches_band": shortfall <= 0,
        "additional_beats_needed": additional,
        "planned_beats": planned_beats,
        "planned_seconds_at_ideal": round(planned_seconds, 2),
        "planned_within_band": low <= planned_seconds <= high,
        "role_slots": _role_slots(planned_beats),
        "added_beat_requirements": [
            "new_story_information_not_repeat",
            "real_motion_not_near_static",
            "narration_within_word_budget",
            "captions_70pct_transparent_background",
        ],
        "reasons": (["existing_beats_cannot_honestly_reach_band"]
                    if additional else []),
    }
