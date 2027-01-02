"""Report-only daily status aggregator for the Astra pipeline.

One pure function that answers, from already-recorded state only:

- what is actually live today (receipts, via ``receipt_reconcile`` --
  never the raw counters alone),
- how much eligible supply remains (supply diagnostic, tolerant of
  missing/renamed keys: unknown stays unknown, never faked as zero
  supply or as healthy),
- what the staged long-form plan allows today (``long_ramp`` advisory
  cap with its named blockers),
- the viewer-visible duration gap: today's confirmed Shorts whose
  recorded story beats sum well under the 45-60s experiment target.

It never mutates state, never uploads, never approves and never sets
``publisher_eligible``.  Analytics-derived numbers (views, watch hours,
revenue, YPP pace) are reported as ``unverified`` unless the caller
passes verified figures in -- this module invents none.
"""

from __future__ import annotations

from datetime import datetime

from astra_v2.long_ramp import plan_long_day
from astra_v2.receipt_reconcile import reconcile_receipts

TARGET_SHORT_SECONDS = (45.0, 60.0)


def _supply_summary(diagnostic) -> dict:
    if not isinstance(diagnostic, dict):
        return {"known": False, "eligible": None, "blocked": None,
                "top_block_reason": None}
    eligible = diagnostic.get("eligible")
    if not isinstance(eligible, int) or isinstance(eligible, bool):
        eligible = diagnostic.get("eligible_count")
    blocked = diagnostic.get("blocked")
    if not isinstance(blocked, int) or isinstance(blocked, bool):
        blocked = diagnostic.get("blocked_count")
    reasons = diagnostic.get("blocked_reasons") or diagnostic.get(
        "block_reasons") or {}
    top = None
    if isinstance(reasons, dict) and reasons:
        name, count = max(reasons.items(), key=lambda kv: kv[1]
                          if isinstance(kv[1], (int, float)) else -1)
        top = {"reason": name, "count": count}
    known = isinstance(eligible, int) and not isinstance(eligible, bool)
    return {"known": known,
            "eligible": eligible if known else None,
            "blocked": blocked if isinstance(blocked, int)
            and not isinstance(blocked, bool) else None,
            "top_block_reason": top}


def _duration_gap(state: dict, receipts: list[dict]) -> dict:
    """Beat-duration sum per confirmed Short today vs the 45-60s target.

    Only receipts whose published entry carries story_beats with numeric
    durations are scored; the rest are counted as unscored, not assumed
    fine.  Beat sum is a floor on rendered length (intro/outro/captions
    add time), so a beat sum under target is flagged as a gap to check
    against the artifact, not as proof the video is that short.
    """
    published = state.get("published") if isinstance(state, dict) else {}
    if not isinstance(published, dict):
        published = {}
    scored, under = [], []
    for receipt in receipts:
        if receipt.get("format") != "short":
            continue
        entry = published.get(receipt.get("package_id")) or {}
        beats = entry.get("story_beats") if isinstance(entry, dict) else None
        if not isinstance(beats, list) or not beats:
            continue
        durations = [b.get("duration") for b in beats
                     if isinstance(b, dict)]
        if not durations or not all(
                isinstance(d, (int, float)) and not isinstance(d, bool)
                for d in durations):
            continue
        total = round(sum(durations), 2)
        scored.append({"video_id": receipt.get("video_id"),
                       "title": receipt.get("title"),
                       "beat_seconds": total, "beats": len(durations)})
        if total < TARGET_SHORT_SECONDS[0]:
            under.append(scored[-1])
    return {"target_seconds": list(TARGET_SHORT_SECONDS),
            "scored_shorts": len(scored),
            "under_target": under,
            "all_scored_under_target": bool(scored)
            and len(under) == len(scored)}


def build_status_report(state, *, supply_diagnostic=None,
                        long_stage_index: int = 0,
                        eligible_long_supply: int = 0,
                        sourced_topics: int = 0,
                        trend_fresh: bool = False,
                        quota_remaining_uploads: int = 0,
                        verified_analytics: dict | None = None,
                        now: datetime | None = None) -> dict:
    """Aggregate today's verified status. Pure and report-only."""
    reconcile = reconcile_receipts(
        state if isinstance(state, dict) else {}, now=now)
    receipts = reconcile.get("confirmed_receipts", [])
    supply = _supply_summary(supply_diagnostic)
    long_plan = plan_long_day(
        stage_index=long_stage_index,
        eligible_long_supply=eligible_long_supply,
        sourced_topics=sourced_topics,
        trend_fresh=trend_fresh,
        shorts_planned=reconcile.get("confirmed_shorts", 0),
        quota_remaining_uploads=quota_remaining_uploads)
    analytics = (dict(verified_analytics) if isinstance(
        verified_analytics, dict) and verified_analytics
        else {"status": "unverified",
              "note": "analytics access not verified; views/watch "
                      "hours/revenue/YPP pace unknown"})
    return {
        "report_only": True,
        "publisher_eligible": False,
        "day": reconcile.get("day"),
        "uploads": {
            "confirmed_shorts": reconcile.get("confirmed_shorts", 0),
            "confirmed_long": reconcile.get("confirmed_long", 0),
            "pending_count": reconcile.get("pending_count", 0),
            "counters_clean": reconcile.get("clean", False),
            "problems": reconcile.get("problems", []),
            "receipts": receipts,
            "last_receipt": receipts[-1] if receipts else None,
        },
        "supply": supply,
        "long_plan": long_plan,
        "duration_gap": _duration_gap(
            state if isinstance(state, dict) else {}, receipts),
        "analytics": analytics,
    }
