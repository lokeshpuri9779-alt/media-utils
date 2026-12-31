"""YouTube Partner Programme (YPP) readiness tracker (read-only, local).

Thresholds and dates are taken from section 1.1 ("Entry thresholds — and a
deadline one month away") of the monetisation roadmap:
``workspace/goals/astra-video-engine-audit-and-improvements/files/``
``MONETISATION_AUTOMATION_ROADMAP.md`` (prepared 2027-01-01), which cites
YouTube Help, "Changes to the YouTube Partner Programme" and "YouTube Shorts
monetisation policies".  In summary, per that section:

* Fan funding / Shopping (unchanged on 2027-02-01): 500 subscribers plus
  3M qualified Shorts views in 90 days OR 3,000 watch hours in 12 months.
  (The roadmap also lists 3 public uploads in 90 days; this tracker has no
  input for that, so it is reported as an unchecked requirement.)
* Ad + Premium revenue, new applicants applying before 2027-02-01:
  1,000 subscribers plus 10M qualified Shorts views in 90 days OR
  4,000 qualified watch hours in 12 months.
* Ad + Premium revenue, new applicants from 2027-02-01: 1,000 subscribers
  plus 20M qualified Shorts views in 90 days OR 8,000 watch hours in
  365 days.  Applying on or before 2027-01-31 therefore uses the lower
  10M / 4,000-hour bar.
* Shorts Creator Pool keep-qualifying rule from 2027-02-01: 10M qualified
  Shorts views in the trailing 90 days is required every month, or Shorts
  earn nothing from the pool that month.

This module only compares caller-supplied channel numbers against those
thresholds.  It does not contact YouTube, estimate revenue, or guarantee
views, subscribers, acceptance into the Partner Programme, or earnings.
Other YPP requirements named in roadmap section 1.1 (no active Community
Guidelines strikes, 2-Step Verification, eligible country, advanced-features
access, a linked AdSense for YouTube account, and accepting updated terms
by 2027-01-31 for existing partners) are NOT checked here; they are listed
in the output as unchecked so ``application_ready`` is never mistaken for
full eligibility.

Input (JSON object)::

    {
      "subscribers": 850,                  // required, integer >= 0
      "shorts_views_90d": 6400000,         // required, integer >= 0
      "watch_hours_12m": 1200.5,           // optional, number >= 0
      "as_of": "2027-01-15",               // required, ISO date YYYY-MM-DD
      "uploads_per_day": 3,                // optional, number > 0
      "daily_views_history": [42000, ...]  // optional, non-empty list >= 0
    }

Validation is fail-closed: unknown keys, missing required fields, wrong
types (including booleans and non-finite numbers), negative counts, and
malformed dates all raise :class:`YppInputError` instead of being guessed
at or silently defaulted.  In particular, omitting ``watch_hours_12m``
means the watch-hours path is reported as not provided and treated as
unmet — never assumed satisfied.

Pace maths note: "required views/day" divides the shortfall by the days
remaining in the window.  Because the 90-day figure is a trailing window,
older views roll off as new ones arrive, so these rates are lower bounds
that assume the current 90-day total is fully retained.  The sustained
rates (threshold / 90) are reported alongside for the steady state.

CLI::

    python -m astra_v2.ypp_tracker status.json [--json]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

__all__ = [
    "DISCLAIMER",
    "YppInputError",
    "evaluate",
    "format_human",
    "main",
    "validate_status",
]

DISCLAIMER = (
    "Disclaimer: threshold arithmetic only, based on the numbers supplied. "
    "This does not guarantee views, subscribers, acceptance into the "
    "YouTube Partner Programme, or any revenue, and it is not a revenue "
    "estimate. YouTube reviews channels as a whole and can refuse or "
    "remove monetisation."
)

# Roadmap section 1.1 dates.
APPLY_BEFORE_DATE = date(2027, 1, 31)  # last day at the 10M / 4,000h bar
NEW_THRESHOLDS_FROM = date(2027, 2, 1)  # 20M / 8,000h for new applicants

_FAN_FUNDING = {
    "label": "Fan funding / Shopping",
    "subscribers_required": 500,
    "shorts_views_90d_required": 3_000_000,
    "watch_hours_12m_required": 3_000,
}
_AD_PRE_FEB_2027 = {
    "label": "Ad + Premium revenue (apply on or before 2027-01-31)",
    "subscribers_required": 1_000,
    "shorts_views_90d_required": 10_000_000,
    "watch_hours_12m_required": 4_000,
}
_AD_FROM_FEB_2027 = {
    "label": "Ad + Premium revenue (new applicants from 2027-02-01)",
    "subscribers_required": 1_000,
    "shorts_views_90d_required": 20_000_000,
    "watch_hours_12m_required": 8_000,
}
_KEEP_QUALIFYING_VIEWS_90D = 10_000_000

_ALLOWED_KEYS = {
    "subscribers",
    "shorts_views_90d",
    "watch_hours_12m",
    "as_of",
    "uploads_per_day",
    "daily_views_history",
}
_REQUIRED_KEYS = ("subscribers", "shorts_views_90d", "as_of")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_UNCHECKED_REQUIREMENTS = [
    "3 public uploads in the last 90 days (fan-funding tier)",
    "no active Community Guidelines strikes",
    "2-Step Verification enabled",
    "eligible country and advanced-features access",
    "one active AdSense for YouTube account linked to the channel",
    "existing partners: accept updated YPP terms in YouTube Studio "
    "by 2027-01-31",
    "channel-level originality / inauthentic-content review",
]


class YppInputError(ValueError):
    """Raised when the status input is missing, malformed, or implausible."""


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _require_count(data: dict, key: str) -> int:
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise YppInputError(f"{key} must be an integer count, got {value!r}")
    if value < 0:
        raise YppInputError(f"{key} must be >= 0, got {value}")
    return value


def validate_status(data: Any) -> dict:
    """Validate raw input and return a normalised status dict.

    Fail-closed: anything missing, mistyped, negative, non-finite, or
    unrecognised raises :class:`YppInputError` with a specific message.
    """
    if not isinstance(data, dict):
        raise YppInputError(
            f"status must be a JSON object, got {type(data).__name__}"
        )
    unknown = sorted(set(data) - _ALLOWED_KEYS)
    if unknown:
        raise YppInputError(
            f"unknown field(s): {', '.join(unknown)}; "
            f"allowed fields: {', '.join(sorted(_ALLOWED_KEYS))}"
        )
    for key in _REQUIRED_KEYS:
        if key not in data:
            raise YppInputError(f"missing required field: {key}")

    status: dict[str, Any] = {
        "subscribers": _require_count(data, "subscribers"),
        "shorts_views_90d": _require_count(data, "shorts_views_90d"),
        "watch_hours_12m": None,
        "uploads_per_day": None,
        "daily_views_history": None,
    }

    raw_date = data["as_of"]
    if not isinstance(raw_date, str) or not _DATE_RE.match(raw_date):
        raise YppInputError(
            f"as_of must be an ISO date string YYYY-MM-DD, got {raw_date!r}"
        )
    try:
        status["as_of"] = date.fromisoformat(raw_date)
    except ValueError:
        raise YppInputError(f"as_of is not a real calendar date: {raw_date!r}")

    if "watch_hours_12m" in data:
        hours = data["watch_hours_12m"]
        if not _is_number(hours) or not math.isfinite(hours):
            raise YppInputError(
                f"watch_hours_12m must be a finite number, got {hours!r}"
            )
        if hours < 0:
            raise YppInputError(f"watch_hours_12m must be >= 0, got {hours}")
        status["watch_hours_12m"] = float(hours)

    if "uploads_per_day" in data:
        uploads = data["uploads_per_day"]
        if not _is_number(uploads) or not math.isfinite(uploads):
            raise YppInputError(
                f"uploads_per_day must be a finite number, got {uploads!r}"
            )
        if uploads <= 0:
            raise YppInputError(f"uploads_per_day must be > 0, got {uploads}")
        status["uploads_per_day"] = float(uploads)

    if "daily_views_history" in data:
        history = data["daily_views_history"]
        if not isinstance(history, list) or not history:
            raise YppInputError(
                "daily_views_history must be a non-empty list of daily "
                f"view counts, got {history!r}"
            )
        cleaned = []
        for index, entry in enumerate(history):
            if not _is_number(entry) or not math.isfinite(entry):
                raise YppInputError(
                    f"daily_views_history[{index}] must be a finite number, "
                    f"got {entry!r}"
                )
            if entry < 0:
                raise YppInputError(
                    f"daily_views_history[{index}] must be >= 0, got {entry}"
                )
            cleaned.append(float(entry))
        status["daily_views_history"] = cleaned

    return status


def _component(value: float | None, required: float) -> dict:
    if value is None:
        return {
            "value": None,
            "required": required,
            "provided": False,
            "met": False,
            "progress_pct": None,
            "shortfall": None,
        }
    return {
        "value": value,
        "required": required,
        "provided": True,
        "met": value >= required,
        "progress_pct": round(min(100.0, value / required * 100.0), 2),
        "shortfall": max(0, required - value),
    }


def _evaluate_tier(spec: dict, status: dict) -> dict:
    subscribers = _component(
        status["subscribers"], spec["subscribers_required"]
    )
    views = _component(
        status["shorts_views_90d"], spec["shorts_views_90d_required"]
    )
    hours = _component(
        status["watch_hours_12m"], spec["watch_hours_12m_required"]
    )
    # Either the Shorts-views path or the watch-hours path can satisfy the
    # viewing requirement; an unprovided hours figure never counts as met.
    viewing_progress = max(
        views["progress_pct"], hours["progress_pct"] or 0.0
    )
    return {
        "label": spec["label"],
        "met": bool(
            subscribers["met"] and (views["met"] or hours["met"])
        ),
        "progress_pct": round(
            min(subscribers["progress_pct"], viewing_progress), 2
        ),
        "subscribers": subscribers,
        "shorts_views_90d": views,
        "watch_hours_12m": hours,
        "shortfall": {
            "subscribers": subscribers["shortfall"],
            "shorts_views_90d": views["shortfall"],
            "watch_hours_12m": hours["shortfall"],
        },
    }


def _required_per_day(shortfall: int, days: int) -> int:
    if shortfall <= 0:
        return 0
    return math.ceil(shortfall / days)


def evaluate(data: Any) -> dict:
    """Evaluate a raw status mapping and return the readiness report."""
    status = validate_status(data)
    as_of: date = status["as_of"]
    views_now = status["shorts_views_90d"]

    tiers = {
        "fan_funding": _evaluate_tier(_FAN_FUNDING, status),
        "ad_pre_feb_2027": _evaluate_tier(_AD_PRE_FEB_2027, status),
        "ad_from_feb_2027": _evaluate_tier(_AD_FROM_FEB_2027, status),
    }
    applicable_key = (
        "ad_pre_feb_2027" if as_of < NEW_THRESHOLDS_FROM
        else "ad_from_feb_2027"
    )

    # Pace to the apply-before-February bar: inclusive day count, so on
    # 2027-01-31 itself one day (today) remains.
    shortfall_10m = max(0, 10_000_000 - views_now)
    shortfall_20m = max(0, 20_000_000 - views_now)
    if as_of <= APPLY_BEFORE_DATE:
        days_left_to_apply = (APPLY_BEFORE_DATE - as_of).days + 1
        required_to_10m = _required_per_day(shortfall_10m, days_left_to_apply)
    else:
        days_left_to_apply = None
        required_to_10m = None
    # Post-February bar over a fresh 90-day window.
    required_to_20m = _required_per_day(shortfall_20m, 90)

    uploads = status["uploads_per_day"]

    def per_video(required_per_day: int | None) -> int | None:
        if required_per_day is None or uploads is None:
            return None
        return math.ceil(required_per_day / uploads)

    history = status["daily_views_history"]
    pace = (sum(history) / len(history)) if history else None

    def projected_date(shortfall: int) -> str | None:
        if pace is None:
            return None
        if shortfall <= 0:
            return as_of.isoformat()  # threshold already reached
        if pace <= 0:
            return None
        days_needed = math.ceil(shortfall / pace)
        if days_needed > 36_500:  # >100 years: not a meaningful projection
            return None
        return (as_of + timedelta(days=days_needed)).isoformat()

    keep_shortfall = max(0, _KEEP_QUALIFYING_VIEWS_90D - views_now)

    return {
        "as_of": as_of.isoformat(),
        "days_until_2027_02_01": (NEW_THRESHOLDS_FROM - as_of).days,
        "applicable_ad_tier": applicable_key,
        "inputs": {
            "subscribers": status["subscribers"],
            "shorts_views_90d": views_now,
            "watch_hours_12m": status["watch_hours_12m"],
            "uploads_per_day": uploads,
            "daily_views_history_days": len(history) if history else None,
        },
        "tiers": tiers,
        "keep_qualifying_monthly": {
            "label": (
                "Shorts Creator Pool keep-qualifying rule "
                "(from 2027-02-01, every month)"
            ),
            "shorts_views_90d_required": _KEEP_QUALIFYING_VIEWS_90D,
            "met": views_now >= _KEEP_QUALIFYING_VIEWS_90D,
            "progress_pct": round(
                min(100.0, views_now / _KEEP_QUALIFYING_VIEWS_90D * 100.0), 2
            ),
            "shortfall": keep_shortfall,
            "sustained_views_per_day": math.ceil(
                _KEEP_QUALIFYING_VIEWS_90D / 90
            ),
            "note": (
                "From 2027-02-01, dipping below 10M qualified Shorts views "
                "in the trailing 90 days means Shorts earn nothing from "
                "the Creator Pool that month (roadmap section 1.1)."
            ),
        },
        "pace": {
            "days_remaining_to_apply_before_feb": days_left_to_apply,
            "required_views_per_day_to_10m_by_2027_01_31": required_to_10m,
            "required_views_per_day_to_20m_over_90d": required_to_20m,
            "sustained_views_per_day_for_10m_90d": math.ceil(10_000_000 / 90),
            "sustained_views_per_day_for_20m_90d": math.ceil(20_000_000 / 90),
            "required_avg_views_per_video": {
                "to_10m_by_2027_01_31": per_video(required_to_10m),
                "to_20m_over_90d": per_video(required_to_20m),
            },
            "current_daily_pace": round(pace, 2) if pace is not None else None,
            "projected_date_to_10m_views": projected_date(shortfall_10m),
            "projected_date_to_20m_views": projected_date(shortfall_20m),
            "note": (
                "Required-per-day figures divide the shortfall by the "
                "days left and assume the current trailing-90-day total "
                "is fully retained; because older views roll off the "
                "window, treat them as lower bounds. Projections extend "
                "the mean of daily_views_history and likewise ignore "
                "roll-off and subscriber growth."
            ),
        },
        # Thresholds only — see unchecked_requirements.  Never a promise
        # of acceptance.
        "application_ready": tiers[applicable_key]["met"],
        "fan_funding_ready": tiers["fan_funding"]["met"],
        "unchecked_requirements": list(_UNCHECKED_REQUIREMENTS),
        "disclaimer": DISCLAIMER,
    }


def _fmt(value: float | None) -> str:
    if value is None:
        return "not provided"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return f"{value:,}"


def _tier_lines(tier: dict) -> list[str]:
    state = "MET" if tier["met"] else "not met"
    lines = [f"{tier['label']}: {state} ({tier['progress_pct']:.2f}% overall)"]
    for key, name in (
        ("subscribers", "subscribers"),
        ("shorts_views_90d", "Shorts views / 90d"),
        ("watch_hours_12m", "watch hours / 12m"),
    ):
        comp = tier[key]
        if not comp["provided"]:
            lines.append(
                f"  {name}: not provided (needs {_fmt(comp['required'])}; "
                "treated as unmet)"
            )
        else:
            mark = "met" if comp["met"] else f"short by {_fmt(comp['shortfall'])}"
            lines.append(
                f"  {name}: {_fmt(comp['value'])} / {_fmt(comp['required'])} "
                f"({comp['progress_pct']:.2f}%, {mark})"
            )
    return lines


def format_human(report: dict) -> str:
    pace = report["pace"]
    keep = report["keep_qualifying_monthly"]
    lines = [
        f"YPP readiness as of {report['as_of']} "
        f"(days until 2027-02-01: {report['days_until_2027_02_01']})",
        "",
    ]
    for key in ("fan_funding", "ad_pre_feb_2027", "ad_from_feb_2027"):
        lines.extend(_tier_lines(report["tiers"][key]))
    lines += [
        "",
        f"{keep['label']}: "
        f"{'MET' if keep['met'] else 'not met'} "
        f"({keep['progress_pct']:.2f}%, shortfall {_fmt(keep['shortfall'])}, "
        f"sustained {_fmt(keep['sustained_views_per_day'])} views/day)",
        f"  {keep['note']}",
        "",
        "Pace:",
    ]
    if pace["required_views_per_day_to_10m_by_2027_01_31"] is None:
        lines.append(
            "  10M by 2027-01-31: window closed (as_of is after 2027-01-31)"
        )
    else:
        lines.append(
            "  Required to reach 10M by 2027-01-31: "
            f"{_fmt(pace['required_views_per_day_to_10m_by_2027_01_31'])} "
            f"views/day over {pace['days_remaining_to_apply_before_feb']} "
            "day(s) remaining (inclusive)"
        )
    lines.append(
        "  Required to reach 20M over 90 days: "
        f"{_fmt(pace['required_views_per_day_to_20m_over_90d'])} views/day "
        f"(sustained rate for 20M/90d: "
        f"{_fmt(pace['sustained_views_per_day_for_20m_90d'])}/day; "
        f"for 10M/90d: {_fmt(pace['sustained_views_per_day_for_10m_90d'])}/day)"
    )
    per_video = pace["required_avg_views_per_video"]
    if report["inputs"]["uploads_per_day"] is not None:
        lines.append(
            "  Required avg views/video at "
            f"{_fmt(report['inputs']['uploads_per_day'])} uploads/day: "
            f"{_fmt(per_video['to_10m_by_2027_01_31'])} (10M by 2027-01-31), "
            f"{_fmt(per_video['to_20m_over_90d'])} (20M over 90d)"
        )
    if pace["current_daily_pace"] is not None:
        lines.append(
            f"  Current daily pace (history mean): "
            f"{_fmt(pace['current_daily_pace'])} views/day; projected to "
            f"10M: {pace['projected_date_to_10m_views'] or 'not projected at this pace'}; "
            f"to 20M: {pace['projected_date_to_20m_views'] or 'not projected at this pace'}"
        )
    lines += [
        f"  {pace['note']}",
        "",
        f"Application-ready (applicable ad-tier thresholds only): "
        f"{'YES' if report['application_ready'] else 'NO'}",
        f"Fan-funding thresholds met: "
        f"{'YES' if report['fan_funding_ready'] else 'NO'}",
        "Not checked by this tracker: "
        + "; ".join(report["unchecked_requirements"])
        + ".",
        "",
        report["disclaimer"],
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m astra_v2.ypp_tracker",
        description=(
            "Compare channel numbers in a JSON file against YouTube "
            "Partner Programme thresholds (roadmap section 1.1). "
            "Read-only; no revenue estimates."
        ),
    )
    parser.add_argument("status_json", help="path to the status JSON file")
    parser.add_argument(
        "--json", action="store_true", help="emit the report as JSON"
    )
    args = parser.parse_args(argv)

    try:
        raw = Path(args.status_json).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"error: cannot read {args.status_json}: {exc}", file=sys.stderr)
        return 2
    try:
        # parse_constant rejects NaN/Infinity, which json otherwise accepts.
        data = json.loads(
            raw,
            parse_constant=lambda name: (_ for _ in ()).throw(
                YppInputError(f"non-finite number not allowed: {name}")
            ),
        )
        report = evaluate(data)
    except (json.JSONDecodeError, YppInputError) as exc:
        print(f"error: invalid status input: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_human(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
