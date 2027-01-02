"""Shadow-orchestrator scorecard: production (A) vs shadow (B) samples.

Lokesh's architecture rule (2027-01-01): Muse-as-orchestrator stays
shadow/offline until a measurable quality + cost comparison earns
promotion.  This module turns scored samples into that comparison so
the decision is computed, not eyeballed:

- Each sample is a dict with measured fields only: ``duration_s``,
  ``median_frame_diff``, ``mean_frame_diff``, ``lufs``,
  ``caption_transparent`` (bool), ``hook_first_2s`` (bool),
  ``cost_inr`` and ``paired_brief_id`` (same id = same brief both arms).
- ``evaluate_shadow(a_samples, b_samples)`` reports medians per arm,
  the motion/length gaps, loudness parity, and whether the promotion
  bar is met: >=5 *paired same-brief* samples, B at least matching A
  on motion/length/captions/hook, B cost exactly Rs0, and an explicit
  ``lokesh_approved_sample=True`` passed by a human decision.

Report-only: never renders, uploads, approves or sets
``publisher_eligible``; the live publisher, quota, copyright and
originality gates are untouched.  Missing measurements fail closed:
an unmeasured field counts against promotion, never for it.
"""

from __future__ import annotations

import math
import statistics

MIN_PAIRED_SAMPLES = 5
TARGET_BAND_S = (45.0, 60.0)
LOUDNESS_PARITY_LU = 0.5


def _num(sample, key):
    value = sample.get(key) if isinstance(sample, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _median(samples, key):
    values = [v for v in (_num(s, key) for s in samples) if v is not None]
    return round(statistics.median(values), 4) if values else None


def _arm_summary(samples):
    return {
        "samples": len(samples),
        "median_duration_s": _median(samples, "duration_s"),
        "median_frame_diff": _median(samples, "median_frame_diff"),
        "mean_frame_diff": _median(samples, "mean_frame_diff"),
        "median_lufs": _median(samples, "lufs"),
        "caption_transparent_all": bool(samples) and all(
            s.get("caption_transparent") is True for s in samples),
        "hook_first_2s_all": bool(samples) and all(
            s.get("hook_first_2s") is True for s in samples),
        "in_band_all": bool(samples) and all(
            (_num(s, "duration_s") or 0) >= TARGET_BAND_S[0]
            and (_num(s, "duration_s") or 0) <= TARGET_BAND_S[1]
            for s in samples),
        "total_cost_inr": round(sum(
            _num(s, "cost_inr") or 0.0 for s in samples), 2),
        "cost_measured_all": bool(samples) and all(
            _num(s, "cost_inr") is not None for s in samples),
    }


def evaluate_shadow(a_samples, b_samples, *,
                    lokesh_approved_sample=False) -> dict:
    """Compare arms; promotion only on the full measured bar."""
    a = [s for s in (a_samples or []) if isinstance(s, dict)]
    b = [s for s in (b_samples or []) if isinstance(s, dict)]
    a_sum, b_sum = _arm_summary(a), _arm_summary(b)

    a_briefs = {s.get("paired_brief_id") for s in a
                if s.get("paired_brief_id")}
    b_briefs = {s.get("paired_brief_id") for s in b
                if s.get("paired_brief_id")}
    paired = sorted(a_briefs & b_briefs)

    reasons = []
    if len(paired) < MIN_PAIRED_SAMPLES:
        reasons.append(
            f"paired_same_brief_samples_{len(paired)}_of_"
            f"{MIN_PAIRED_SAMPLES}")
    if not lokesh_approved_sample:
        reasons.append("lokesh_approved_sample_missing")
    if not b_sum["cost_measured_all"] or b_sum["total_cost_inr"] != 0:
        reasons.append("shadow_cost_not_verified_zero")
    if b_sum["median_frame_diff"] is None or (
            a_sum["median_frame_diff"] is not None
            and b_sum["median_frame_diff"] < a_sum["median_frame_diff"]):
        reasons.append("shadow_motion_below_production")
    if not b_sum["in_band_all"]:
        reasons.append("shadow_duration_outside_45_60_band")
    if not b_sum["caption_transparent_all"]:
        reasons.append("shadow_captions_not_70pct_transparent")
    if not b_sum["hook_first_2s_all"]:
        reasons.append("shadow_hook_missing")

    motion_ratio = None
    if a_sum["median_frame_diff"] and b_sum["median_frame_diff"]:
        motion_ratio = round(
            b_sum["median_frame_diff"] / a_sum["median_frame_diff"], 2)
    loudness_gap = None
    if a_sum["median_lufs"] is not None and b_sum["median_lufs"] is not None:
        loudness_gap = round(abs(a_sum["median_lufs"]
                                 - b_sum["median_lufs"]), 2)

    return {
        "report_only": True,
        "publisher_eligible": False,
        "production_a": a_sum,
        "shadow_b": b_sum,
        "paired_same_brief": paired,
        "motion_ratio_b_over_a": motion_ratio,
        "loudness_gap_lu": loudness_gap,
        "loudness_parity": (loudness_gap is not None
                            and loudness_gap <= LOUDNESS_PARITY_LU),
        "promotion_ready": not reasons,
        "promotion_blockers": reasons,
    }
