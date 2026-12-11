"""Read-only admission preflight for the separate caption-only publisher lane.

This contract consumes an explicitly supplied durable-state snapshot. It does
not fetch credentials, mutate state, enqueue candidates, approve production,
or publish. Unknown/incomplete state fails closed.
"""
from __future__ import annotations

from datetime import datetime, timezone
import re

from astra_v2.control import IST, due, parse_time

SCHEMA = "astra.caption.admission_preflight.v1"
MAX_DAILY_UPLOADS = 100
MIN_UPLOAD_SPACING_MINUTES = 5


def evaluate_caption_admission(*, candidate, durable_state, now=None,
                               max_daily_uploads=MAX_DAILY_UPLOADS,
                               min_spacing_minutes=MIN_UPLOAD_SPACING_MINUTES):
    """Evaluate metadata, duplicate and rate-limit preconditions without writes."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("preflight_now_must_be_timezone_aware")
    if type(max_daily_uploads) is not int or not 1 <= max_daily_uploads <= MAX_DAILY_UPLOADS:
        raise ValueError("invalid_daily_upload_limit")
    if type(min_spacing_minutes) is not int or not MIN_UPLOAD_SPACING_MINUTES <= min_spacing_minutes <= 1440:
        raise ValueError("invalid_minimum_spacing")

    if not isinstance(candidate, dict):
        raise ValueError("caption_candidate_invalid")
    content_id = candidate.get("content_id")
    if not isinstance(content_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", content_id):
        raise ValueError("caption_candidate_identity_invalid")
    if candidate.get("format") != "short" or candidate.get("renderer") != "caption_only":
        raise ValueError("caption_lane_identity_mismatch")
    for field in ("title", "description"):
        value = candidate.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError("caption_candidate_metadata_incomplete:" + field)
    if candidate.get("production_ready") is not False or candidate.get("approved") is not False or candidate.get("published") is not False:
        raise ValueError("caption_candidate_must_remain_review_only")

    if not isinstance(durable_state, dict) or durable_state.get("version") != 2:
        raise ValueError("durable_publisher_state_missing_or_invalid")
    required_maps = ("published", "pending")
    if any(not isinstance(durable_state.get(k), dict) for k in required_maps):
        raise ValueError("durable_publisher_history_incomplete")
    if not isinstance(durable_state.get("attempts"), int) or isinstance(durable_state.get("attempts"), bool):
        raise ValueError("durable_publisher_attempt_count_invalid")
    if not isinstance(durable_state.get("day"), str) or not durable_state["day"]:
        raise ValueError("durable_publisher_day_missing")
    if durable_state["day"] != now.astimezone(IST).date().isoformat():
        raise ValueError("durable_publisher_day_stale_or_future")
    if durable_state["attempts"] < 0:
        raise ValueError("durable_publisher_attempt_count_invalid")
    if content_id in durable_state["published"] or content_id in durable_state["pending"]:
        raise ValueError("caption_candidate_duplicate_or_pending")

    allowed, reason = due(
        durable_state, now,
        limit=min(max_daily_uploads, MAX_DAILY_UPLOADS),
        spacing_minutes=max(min_spacing_minutes, MIN_UPLOAD_SPACING_MINUTES),
    )
    # Pending work is a global publisher lock, not just a same-ID duplicate.
    if durable_state["pending"]:
        allowed, reason = False, "pending_upload_processing"
    # Reject malformed time fields rather than letting parse_time silently
    # treat them as absent and accidentally declare the queue due.
    for field in ("last_attempt_at", "blocked_until"):
        raw = durable_state.get(field)
        if raw not in (None, "") and parse_time(raw) is None:
            raise ValueError("durable_publisher_time_invalid:" + field)

    return {
        "schema": SCHEMA,
        "content_id": content_id,
        "admission_preflight": "pass" if allowed else "blocked",
        "reason": reason,
        "duplicate_history_checked": True,
        "quota_and_spacing_preflight_checked": True,
        "live_quota_checked": False,
        "final_duplicate_check_required": True,
        "fresh_live_preflight_required": True,
        "production_approved": False,
        "production_ready": False,
        "publisher_eligible": False,
        "queue_written": False,
        "published": False,
    }
