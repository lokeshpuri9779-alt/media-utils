"""High-volume publishing experiment: staged ramp toward 66/day.

Lokesh decision (2027-01-01): high-volume test, policy risk accepted,
target at least 66 published/day. This module designs that experiment
WITHOUT weakening any safeguard: quota, copyright, originality,
monotony/distinctness and approval gates are inputs that can only
reduce or stop the ramp, never bypassed by it. It grants no approval
(``publisher_eligible`` is always False) and is off unless
``ASTRA_VOLUME_TEST=1``.

Feasibility facts encoded here (see docs/VOLUME_TEST.md):
- Publisher code cap: ASTRA_MAX_DAILY_UPLOADS default 100, spacing
  ASTRA_MIN_UPLOAD_INTERVAL_MINUTES default 5 (astra_v2/run.py,
  control.due). 66/day needs >=5.5h of spacing alone.
- YouTube quota: current model is a dedicated uploads bucket
  (100 videos.insert/day, quota_ledger DEFAULT_LIMITS); the legacy
  shared-pool model (1600 units/upload vs 10,000/day) would allow
  only 6/day. Which model the project is on must be verified in the
  Cloud console before any stage above 6/day.
- Supply: eligible pool hit 1 on 2027-01-01; +24 authored stories in
  PR #1697. Nine-lane produces 9 review packages/day. 66/day consumes
  a 30-item buffer in under half a day.
- Distinctness: variety.score_batch fails batches dominated by one
  style/format or with consecutive same-style uploads; at 66/day the
  8 style packs / 8 formats repeat ~8x daily, so monotony and
  inauthentic-content risk scale with volume, not against it.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

TARGET_PER_DAY = 66
CODE_DAILY_CAP = 100            # run.py ASTRA_MAX_DAILY_UPLOADS ceiling
MIN_SPACING_MINUTES = 5         # run.py interval floor
UPLOADS_BUCKET_PER_DAY = 100    # quota_ledger DEFAULT_LIMITS["uploads"]
LEGACY_SHARED_UNITS = 10_000
LEGACY_UPLOAD_UNITS = 1600      # nine_lane_supply_bridge estimate
NINE_LANE_PACKAGES_PER_DAY = 9
SUPPLY_BUFFER_MIN = 30

# Staged ramp: (published/day cap, minimum days at stage before advance)
RAMP_STAGES = (
    (2, 3), (4, 3), (8, 3), (16, 4), (32, 4), (48, 5), (66, 0),
)


def enabled() -> bool:
    return os.getenv("ASTRA_VOLUME_TEST", "0") == "1"


@dataclass(frozen=True)
class StopThresholds:
    viewed_vs_swiped_min: float = 0.55     # below -> rollback
    avg_view_pct_min: float = 0.45
    originality_fail_rate_max: float = 0.10
    monotony_fail_days_max: int = 0        # any fail day blocks advance
    duplicate_rate_max: float = 0.0
    quota_rejections_max: int = 0
    policy_signals_max: int = 0            # claim/strike/limited = stop


def feasibility(*, quota_model: str = "uploads_bucket",
                eligible_supply: int = 0,
                authored_per_day: float = 0.0,
                render_minutes_per_video: float = 12.0,
                parallel_runners: int = 3,
                target: int = TARGET_PER_DAY) -> dict:
    """Honest capacity math for `target` published/day. Report-only."""
    if quota_model == "legacy_shared":
        quota_cap = LEGACY_SHARED_UNITS // LEGACY_UPLOAD_UNITS
        quota_units = target * LEGACY_UPLOAD_UNITS
    elif quota_model == "uploads_bucket":
        quota_cap = UPLOADS_BUCKET_PER_DAY
        quota_units = target  # 1 unit per insert in uploads bucket
    else:
        raise ValueError(f"unknown quota_model {quota_model!r}")
    spacing_hours = target * MIN_SPACING_MINUTES / 60.0
    runner_minutes = target * render_minutes_per_video
    supply_days = (eligible_supply / target) if target else 0.0
    daily_supply = authored_per_day + NINE_LANE_PACKAGES_PER_DAY
    blockers = []
    if target > quota_cap:
        blockers.append(f"quota: {target}/day exceeds {quota_model} cap {quota_cap}/day")
    if target > CODE_DAILY_CAP:
        blockers.append(f"code cap {CODE_DAILY_CAP}/day")
    if daily_supply < target:
        blockers.append(
            f"supply: inflow {daily_supply:g}/day (authored {authored_per_day:g} + "
            f"nine-lane {NINE_LANE_PACKAGES_PER_DAY}) < {target}/day; "
            f"pool of {eligible_supply} lasts {supply_days:.2f} days")
    if eligible_supply < SUPPLY_BUFFER_MIN:
        blockers.append(f"supply buffer {eligible_supply} < {SUPPLY_BUFFER_MIN} minimum")
    return {
        "target_per_day": target,
        "quota_model": quota_model,
        "quota_cap_per_day": quota_cap,
        "quota_units_needed": quota_units,
        "spacing_hours_minimum": round(spacing_hours, 2),
        "runner_minutes_per_day": runner_minutes,
        "runner_wall_hours_at_parallel": round(
            runner_minutes / 60.0 / max(1, parallel_runners), 2),
        "supply_inflow_per_day": daily_supply,
        "supply_pool_days": round(supply_days, 2),
        "feasible": not blockers,
        "blockers": blockers,
        "publisher_eligible": False,
        "approval_required": True,
    }


def stage_cap(stage_index: int) -> int:
    if not 0 <= stage_index < len(RAMP_STAGES):
        raise ValueError("stage_index out of range")
    return RAMP_STAGES[stage_index][0]


def evaluate_day(*, stage_index: int, days_at_stage: int, metrics: dict,
                 thresholds: StopThresholds = StopThresholds()) -> dict:
    """Advance / hold / rollback / stop decision. Fail-closed:
    missing engagement metrics = hold (never advance blind); any
    policy signal = stop; quota rejection = rollback."""
    cap, min_days = RAMP_STAGES[stage_index]
    m = metrics or {}
    reasons = []
    if int(m.get("policy_signals", 0)) > thresholds.policy_signals_max:
        return _decision("stop", stage_index, ["policy signal present"])
    if int(m.get("quota_rejections", 0)) > thresholds.quota_rejections_max:
        return _decision("rollback", max(0, stage_index - 1),
                         ["quota rejection: quota model assumption wrong"])
    if float(m.get("duplicate_rate", 0.0)) > thresholds.duplicate_rate_max:
        return _decision("rollback", max(0, stage_index - 1),
                         ["duplicate published"])
    if float(m.get("originality_fail_rate", 0.0)) > thresholds.originality_fail_rate_max:
        return _decision("rollback", max(0, stage_index - 1),
                         ["originality fail rate above threshold"])
    if int(m.get("monotony_fail_days", 0)) > thresholds.monotony_fail_days_max:
        reasons.append("monotony batch failed; rebalance before advancing")
    if int(m.get("supply_buffer", 0)) < SUPPLY_BUFFER_MIN:
        reasons.append("supply buffer below minimum")
    vvs, avp = m.get("viewed_vs_swiped"), m.get("avg_view_pct")
    if vvs is None or avp is None:
        reasons.append("engagement metrics missing (analytics blind): hold")
    else:
        if float(vvs) < thresholds.viewed_vs_swiped_min:
            return _decision("rollback", max(0, stage_index - 1),
                             [f"viewed-vs-swiped {vvs} below {thresholds.viewed_vs_swiped_min}"])
        if float(avp) < thresholds.avg_view_pct_min:
            reasons.append(f"avg view % {avp} below {thresholds.avg_view_pct_min}")
    if days_at_stage < min_days:
        reasons.append(f"only {days_at_stage}/{min_days} days at stage")
    if reasons:
        return _decision("hold", stage_index, reasons)
    if stage_index >= len(RAMP_STAGES) - 1:
        return _decision("hold", stage_index, ["at target stage; keep measuring"])
    return _decision("advance", stage_index + 1,
                     [f"all gates green for {days_at_stage} days at {cap}/day"])


def _decision(action, next_stage, reasons):
    return {"action": action, "next_stage_index": next_stage,
            "next_cap_per_day": RAMP_STAGES[next_stage][0],
            "reasons": reasons, "publisher_eligible": False,
            "approval_required": True}


def plan_day(*, stage_index: int, eligible_supply: int,
             quota_remaining: int, variety_plans: list | None = None) -> dict:
    """Today's publish cap = min(stage, supply, quota, code cap),
    zero if the variety batch fails monotony QA. Never grants approval."""
    from astra_v2.variety import score_batch
    cap = min(stage_cap(stage_index), max(0, eligible_supply),
              max(0, quota_remaining), CODE_DAILY_CAP)
    reasons = []
    if variety_plans:
        verdict = score_batch(variety_plans[:cap] if cap else variety_plans)
        if verdict["verdict"] == "fail":
            reasons.append(f"monotony QA fail: {verdict['reasons']}")
            cap = 0
    if not enabled():
        reasons.append("ASTRA_VOLUME_TEST not enabled: cap is advisory only")
    slots = [f"{(i * MIN_SPACING_MINUTES) // 60:02d}:{(i * MIN_SPACING_MINUTES) % 60:02d}"
             for i in range(cap)]
    return {"cap_per_day": cap, "stage_index": stage_index,
            "spacing_minutes": MIN_SPACING_MINUTES, "slot_offsets": slots,
            "reasons": reasons, "publisher_eligible": False,
            "approval_required": True}
