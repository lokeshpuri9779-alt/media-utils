"""Staged long-form ramp toward 12 long videos/day (Lokesh, 2027-01-02).

Report-only planner. It never uploads, never approves and never sets
``publisher_eligible``; the existing publisher, its quota ledger, kill
switch, copyright/originality gates and receipt write-back stay the only
path to YouTube. Off unless ``ASTRA_LONG_RAMP=1``, and even then the cap
it returns is advisory input to those gates, never a bypass.

Why staged, and why 12/day is not a switch flip (verified in repo):
- ``astra_v2/long_cadence.long_upload_due`` defaults to 12h spacing, so
  the live lane allows at most ~2 long uploads/day.
- ``longform.choose_episode`` hard-caps 2/day in strict AM/PM slots and
  only schedules the one sourced Planet Clocks episode plus fresh,
  independently sourced trend briefs. There is no supply of 12 distinct,
  sourced, gate-complete long episodes per day yet.
- ``astra_v2/publish_manifest.build_manifest`` defaults ``long_cap=1``.
- Quota: the legacy shared-pool model (1600 units/upload, 10,000/day)
  allows only 6 uploads/day TOTAL, Shorts included. The uploads-bucket
  model (100 inserts/day, ``quota_ledger``) would allow 12 long + Shorts,
  but which model the project is on is unverified, so this planner fails
  closed at 6 total/day until ``quota_model_verified`` is True.
- 12 long/day inside a 07:00-22:30 IST window means a long upload about
  every 84 minutes: notification fatigue and inauthentic-content risk
  scale with that cadence, so each stage must earn the next with
  confirmed receipts, zero policy signals and supply headroom.

Stages (long/day cap, minimum days before advancing):
2 -> 4 -> 6 -> 8 -> 10 -> 12. Advance only on all-green evidence;
quota rejection or originality failures roll back one stage; any policy
signal stops the ramp outright.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

TARGET_LONG_PER_DAY = 12
RAMP_STAGES = ((2, 3), (4, 3), (6, 3), (8, 4), (10, 4), (12, 0))
WINDOW_START_MIN = 7 * 60          # 07:00 IST
WINDOW_END_MIN = 22 * 60 + 30      # 22:30 IST
LEGACY_TOTAL_UPLOADS_PER_DAY = 6   # 10,000 units / 1600 per upload
UPLOADS_BUCKET_PER_DAY = 100


def enabled() -> bool:
    return os.getenv("ASTRA_LONG_RAMP", "0") == "1"


@dataclass(frozen=True)
class LongStopThresholds:
    policy_signals_max: int = 0
    quota_rejections_max: int = 0
    originality_fail_rate_max: float = 0.10
    receipt_rate_min: float = 0.90   # confirmed / planned at stage


def _stage(stage_index: int) -> tuple[int, int]:
    if not 0 <= stage_index < len(RAMP_STAGES):
        raise ValueError("stage_index out of range")
    return RAMP_STAGES[stage_index]


def stage_cap(stage_index: int) -> int:
    return _stage(stage_index)[0]


def slot_times_ist(cap: int) -> list[str]:
    """Evenly spread ``cap`` long slots across the IST daytime window."""
    if cap <= 0:
        return []
    if cap == 1:
        return ["19:00"]           # India prime evening for a single long
    span = WINDOW_END_MIN - WINDOW_START_MIN
    return [
        f"{(WINDOW_START_MIN + round(span * i / (cap - 1))) // 60:02d}:"
        f"{(WINDOW_START_MIN + round(span * i / (cap - 1))) % 60:02d}"
        for i in range(cap)
    ]


def spacing_minutes(cap: int) -> int:
    """Minimum long-to-long spacing implied by the slot window.

    This is the value a future wiring step would pass to
    ``long_upload_due(spacing_hours=spacing_minutes(cap)/60)``; the live
    12h default is untouched by this module.
    """
    if cap <= 1:
        return 12 * 60
    return min(12 * 60, (WINDOW_END_MIN - WINDOW_START_MIN) // (cap - 1))


def plan_long_day(*, stage_index: int, eligible_long_supply: int = 0,
                  sourced_topics: int = 0, trend_fresh: bool = False,
                  shorts_planned: int = 0,
                  quota_remaining_uploads: int = 0,
                  quota_model: str = "legacy_shared",
                  quota_model_verified: bool = False) -> dict:
    """Today's advisory long cap = min(stage, supply, sourced, quota).

    Every input can only reduce the cap. Safe defaults plan zero.
    """
    cap_stage, _ = _stage(stage_index)
    blockers: list[str] = []

    if quota_model == "legacy_shared":
        total_ceiling = LEGACY_TOTAL_UPLOADS_PER_DAY
    elif quota_model == "uploads_bucket":
        total_ceiling = UPLOADS_BUCKET_PER_DAY
        if not quota_model_verified:
            total_ceiling = LEGACY_TOTAL_UPLOADS_PER_DAY
            blockers.append(
                "quota_model_unverified: uploads bucket assumed, "
                "failing closed at legacy 6 total/day")
    else:
        raise ValueError(f"unknown quota_model {quota_model!r}")

    quota_for_long = max(0, min(quota_remaining_uploads,
                                total_ceiling - max(0, shorts_planned)))
    if quota_for_long < cap_stage:
        blockers.append(
            f"quota: {quota_for_long} upload slots for long after "
            f"{shorts_planned} Shorts under {quota_model} ceiling "
            f"{total_ceiling}/day")
    supply = max(0, eligible_long_supply)
    if supply < cap_stage:
        blockers.append(
            f"supply: {supply} gate-complete long episodes eligible, "
            f"stage wants {cap_stage} (choose_episode currently caps "
            "sourced supply at 2/day)")
    sourced = max(0, sourced_topics) if trend_fresh else 0
    if not trend_fresh:
        blockers.append("trend_snapshot_missing_or_stale")
    elif sourced < cap_stage:
        blockers.append(
            f"sourced_topics: {sourced} independent sourced topics, "
            f"stage wants {cap_stage}")

    cap = min(cap_stage, supply, sourced, quota_for_long)
    if not enabled():
        blockers.append("ASTRA_LONG_RAMP not enabled: cap is advisory only")
    return {
        "long_cap_per_day": cap,
        "stage_index": stage_index,
        "stage_cap": cap_stage,
        "target_long_per_day": TARGET_LONG_PER_DAY,
        "slots_ist": slot_times_ist(cap),
        "spacing_minutes": spacing_minutes(cap),
        "manifest_long_cap": cap,   # pass explicitly; default stays 1
        "blockers": blockers,
        "publisher_eligible": False,
    }


def evaluate_long_stage(*, stage_index: int, days_at_stage: int,
                        metrics: dict,
                        thresholds: LongStopThresholds | None = None) -> dict:
    """Advance/hold/rollback/stop from verified stage evidence only."""
    th = thresholds or LongStopThresholds()
    cap, min_days = _stage(stage_index)
    m = metrics or {}

    def decision(action: str, nxt: int, reasons: list[str]) -> dict:
        return {"action": action, "next_stage_index": nxt,
                "next_long_cap_per_day": RAMP_STAGES[nxt][0],
                "reasons": reasons, "publisher_eligible": False}

    if int(m.get("policy_signals", 0)) > th.policy_signals_max:
        return decision("stop", stage_index, ["policy signal present"])
    if int(m.get("quota_rejections", 0)) > th.quota_rejections_max:
        return decision("rollback", max(0, stage_index - 1),
                        ["quota rejection: quota model assumption wrong"])
    if float(m.get("originality_fail_rate", 0.0)) > th.originality_fail_rate_max:
        return decision("rollback", max(0, stage_index - 1),
                        ["originality fail rate above threshold"])
    planned = int(m.get("planned_long", 0))
    confirmed = int(m.get("confirmed_long_receipts", 0))
    reasons: list[str] = []
    if planned <= 0:
        reasons.append("no planned long uploads recorded at stage")
    elif confirmed / planned < th.receipt_rate_min:
        reasons.append(
            f"receipt rate {confirmed}/{planned} below "
            f"{th.receipt_rate_min:.0%}: uploads not landing as planned")
    next_cap = RAMP_STAGES[min(stage_index + 1, len(RAMP_STAGES) - 1)][0]
    if int(m.get("eligible_long_supply", 0)) < next_cap:
        reasons.append(
            f"supply buffer {m.get('eligible_long_supply', 0)} below "
            f"next stage cap {next_cap}/day")
    if days_at_stage < min_days:
        reasons.append(f"only {days_at_stage}/{min_days} days at stage")
    if reasons:
        return decision("hold", stage_index, reasons)
    if stage_index >= len(RAMP_STAGES) - 1:
        return decision("hold", stage_index,
                        ["at 12/day target stage; keep measuring"])
    return decision("advance", stage_index + 1,
                    [f"all gates green for {days_at_stage} days at {cap}/day"])


def feasibility(*, eligible_long_supply: int = 0,
                sourced_topics_per_day: float = 0.0,
                render_minutes_per_long: float = 25.0,
                quota_model_verified: bool = False) -> dict:
    """Honest gap between today's lane and 12 long/day. Report-only."""
    blockers = []
    if eligible_long_supply < TARGET_LONG_PER_DAY:
        blockers.append(
            f"supply: {eligible_long_supply} eligible long episodes vs "
            f"{TARGET_LONG_PER_DAY}/day needed; choose_episode caps "
            "sourced long supply at 2/day (AM/PM slots)")
    if sourced_topics_per_day < TARGET_LONG_PER_DAY:
        blockers.append(
            f"sourcing: {sourced_topics_per_day:g} sourced topics/day vs "
            f"{TARGET_LONG_PER_DAY} distinct sourced episodes/day needed")
    if not quota_model_verified:
        blockers.append(
            "quota: uploads-bucket model unverified; legacy model caps "
            "ALL uploads at 6/day, so 12 long + Shorts cannot fit")
    blockers.append(
        "cadence wiring not done: long_upload_due 12h spacing, "
        "choose_episode 2/day slots and manifest long_cap=1 defaults "
        "must move stage by stage behind the existing gates")
    return {
        "target_long_per_day": TARGET_LONG_PER_DAY,
        "stages": [c for c, _ in RAMP_STAGES],
        "slots_ist_at_target": slot_times_ist(TARGET_LONG_PER_DAY),
        "spacing_minutes_at_target": spacing_minutes(TARGET_LONG_PER_DAY),
        "render_minutes_per_day_at_target":
            TARGET_LONG_PER_DAY * render_minutes_per_long,
        "blockers": blockers,
        "publisher_eligible": False,
    }
