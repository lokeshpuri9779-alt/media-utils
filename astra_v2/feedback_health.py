"""Visible health record for the analytics/learning feedback loop.

Why this exists: ``astra_v2/run.py`` runs the private Analytics collector on a
12-hour cadence but used to swallow every exception into a transient report
string (``feedback: unavailable_<type>``).  The durable state therefore never
showed that analytics had been failing (403 ``permission_error`` since
2026-10-06), genre weights stayed empty, and the learning loop looked alive
while flying blind.

This module is pure and additive: it only records outcomes into the state
dict the publisher already persists.  It never contacts YouTube, never
changes publishing decisions, and never stores secret values — error text is
sanitised (token-like substrings redacted, length capped) before recording.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

STATE_KEY = "feedback_health"
_MAX_SUMMARY = 240
_SECRET_RE = re.compile(
    r"(?i)(ya29\.[A-Za-z0-9_\-]+|1//[A-Za-z0-9_\-]+|"
    r"(?:access_token|refresh_token|client_secret|api_key|authorization)"
    r"\s*[:=]\s*\S+|Bearer\s+\S+)"
)
_HTTP_RE = re.compile(r"\b(400|401|403|404|429|500|502|503)\b")


def _now_iso(now: datetime | None) -> str:
    return (now or datetime.now(timezone.utc)).isoformat()


def sanitise_error(error: BaseException) -> str:
    """One-line, secret-free summary of an exception."""
    text = " ".join(str(error).split())
    text = _SECRET_RE.sub("[redacted]", text)
    return text[:_MAX_SUMMARY]


def classify_error(error: BaseException) -> dict:
    """Bucket an error so state readers can act without log access."""
    text = str(error)
    status = None
    for attr in ("status", "status_code", "code"):
        value = getattr(error, attr, None)
        if isinstance(value, int) and 100 <= value <= 599:
            status = value
            break
    if status is None:
        match = _HTTP_RE.search(text)
        status = int(match.group(1)) if match else None
    lowered = text.lower()
    if status == 403 or "permission" in lowered or "insufficient" in lowered:
        kind = "permission_error"
        hint = ("Stored token likely lacks yt-analytics.readonly scope, the "
                "Analytics/Reporting API is not enabled, or the token belongs "
                "to a different channel owner. Owner re-authorisation needed.")
    elif status == 401 or "invalid_grant" in lowered or "unauthorized" in lowered:
        kind = "auth_error"
        hint = "Token revoked/expired; owner re-authorisation needed."
    elif status == 429 or "quota" in lowered:
        kind = "quota_error"
        hint = "Quota/rate limit; retry on the normal cadence."
    elif status is not None and status >= 500:
        kind = "upstream_error"
        hint = "YouTube-side error; retry on the normal cadence."
    else:
        kind = "error"
        hint = "See last_error_summary; check workflow logs."
    return {"kind": kind, "http_status": status, "hint": hint}


def _prior(state: dict) -> dict:
    prior = state.get(STATE_KEY)
    return dict(prior) if isinstance(prior, dict) else {}


def record_feedback_success(state: dict, analytics_state: dict | None,
                            now: datetime | None = None) -> dict:
    """Record a completed feedback cycle. Returns the health record.

    A cycle that completes but reports zero successful analytics queries is
    recorded as ``degraded``, not ``ok`` — completion is not learning.
    """
    analytics_state = analytics_state if isinstance(analytics_state, dict) else {}
    queries_ok = analytics_state.get("queries_succeeded")
    videos = analytics_state.get("videos_updated", 0)
    healthy = bool(videos) or (isinstance(queries_ok, int) and queries_ok > 0)
    prior = _prior(state)
    record = {
        "status": "ok" if healthy else "degraded",
        "last_attempt_at": _now_iso(now),
        "last_success_at": _now_iso(now) if healthy else prior.get("last_success_at", ""),
        "consecutive_failures": 0 if healthy else int(prior.get("consecutive_failures", 0) or 0) + 1,
        "analytics_status": analytics_state.get("status", "unknown"),
        "videos_updated": videos,
        "queries_succeeded": queries_ok if isinstance(queries_ok, int) else None,
        "last_error_kind": "" if healthy else prior.get("last_error_kind", ""),
        "last_error_summary": "" if healthy else prior.get("last_error_summary", ""),
    }
    state[STATE_KEY] = record
    return record


def record_feedback_failure(state: dict, error: BaseException,
                            now: datetime | None = None) -> dict:
    """Record a failed feedback cycle durably instead of swallowing it."""
    prior = _prior(state)
    info = classify_error(error)
    record = {
        "status": "error",
        "last_attempt_at": _now_iso(now),
        "last_success_at": prior.get("last_success_at", ""),
        "consecutive_failures": int(prior.get("consecutive_failures", 0) or 0) + 1,
        "analytics_status": prior.get("analytics_status", "unknown"),
        "videos_updated": 0,
        "queries_succeeded": 0,
        "last_error_kind": info["kind"],
        "last_error_http_status": info["http_status"],
        "last_error_type": type(error).__name__,
        "last_error_summary": sanitise_error(error),
        "hint": info["hint"],
    }
    state[STATE_KEY] = record
    return record


def feedback_is_stale(state: dict, now: datetime | None = None,
                      max_age_hours: float = 36.0) -> bool:
    """True when no successful learning cycle is recorded within the window."""
    record = _prior(state)
    raw = record.get("last_success_at") or ""
    if not raw:
        return True
    try:
        last = datetime.fromisoformat(raw)
    except ValueError:
        return True
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    return current - last > timedelta(hours=max_age_hours)
