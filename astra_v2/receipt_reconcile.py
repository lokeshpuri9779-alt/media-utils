"""Report-only reconciliation of autonomy publication receipts.

The live publisher's state (``astra_v2_state.json`` on the ``astra-state``
branch) carries counters (``attempts``, ``confirmed_today``) next to the
``published`` receipt map and the ``pending`` map.  Counters and receipts
have disagreed before, and a status report that repeats a counter without
checking it against receipts can claim uploads that never landed -- or
miss ones that did.

``reconcile_receipts`` is a pure, read-only check: given the parsed state
it recounts the day's confirmed receipts from the receipt map itself,
splits them by format (Shorts vs long-form, reported separately), and
flags every inconsistency by name:

- ``confirmed_today`` / ``attempts`` disagreeing with the receipts,
- a receipt with no ``video_id`` or no title (not a verified receipt),
- the same ``video_id`` recorded under two package ids (duplicate),
- a receipt confirmed in the future, or with an unparseable timestamp,
- pending entries that are also already published.

It never mutates the state, never uploads, never approves and never sets
``publisher_eligible``.  A clean report means the counters may be quoted;
a flagged report means quote the receipt list, not the counters.
"""

from __future__ import annotations

from datetime import datetime, timezone


def _parse_ts(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def reconcile_receipts(state: dict, *, day: str | None = None,
                       now: datetime | None = None) -> dict:
    """Recount one day's confirmed receipts and flag counter drift.

    ``day`` defaults to the state's own ``day`` field.  Receipts count
    toward the day their ``confirmed_at`` falls on (UTC, matching how the
    state file records timestamps).  Malformed input fails closed: it is
    reported as flagged, never as clean.
    """
    problems: list[str] = []
    if not isinstance(state, dict):
        return {
            "report_only": True,
            "publisher_eligible": False,
            "clean": False,
            "problems": ["state_not_a_dict"],
            "day": day,
            "confirmed_receipts": [],
            "confirmed_shorts": 0,
            "confirmed_long": 0,
            "pending_count": 0,
        }
    day = day or state.get("day")
    if not isinstance(day, str) or not day:
        problems.append("missing_day")
        day = None
    current = now or datetime.now(timezone.utc)

    published = state.get("published")
    if not isinstance(published, dict):
        problems.append("published_not_a_dict")
        published = {}
    pending = state.get("pending")
    if not isinstance(pending, dict):
        problems.append("pending_not_a_dict")
        pending = {}

    receipts: list[dict] = []
    seen_video_ids: dict[str, str] = {}
    for package_id, entry in published.items():
        if not isinstance(entry, dict):
            problems.append(f"receipt_not_a_dict:{package_id}")
            continue
        video_id = entry.get("video_id")
        if not (isinstance(video_id, str) and video_id.strip()):
            problems.append(f"receipt_missing_video_id:{package_id}")
            continue
        if video_id in seen_video_ids:
            problems.append(
                f"duplicate_video_id:{video_id}"
                f":{seen_video_ids[video_id]}+{package_id}")
        else:
            seen_video_ids[video_id] = package_id
        confirmed_at = _parse_ts(entry.get("confirmed_at"))
        if confirmed_at is None:
            problems.append(f"receipt_bad_confirmed_at:{package_id}")
            continue
        if confirmed_at > current:
            problems.append(f"receipt_confirmed_in_future:{package_id}")
        if day is not None and confirmed_at.date().isoformat() != day:
            continue
        if not str(entry.get("title") or "").strip():
            problems.append(f"receipt_missing_title:{package_id}")
        fmt = entry.get("format") or "short"
        if fmt not in ("short", "long"):
            problems.append(f"receipt_unknown_format:{package_id}:{fmt}")
        receipts.append({
            "package_id": package_id,
            "video_id": video_id,
            "title": entry.get("title"),
            "format": fmt,
            "confirmed_at": entry.get("confirmed_at"),
            "uploaded_at": entry.get("uploaded_at"),
        })

    receipts.sort(key=lambda r: str(r["confirmed_at"]))
    confirmed_shorts = sum(1 for r in receipts if r["format"] == "short")
    confirmed_long = sum(1 for r in receipts if r["format"] == "long")

    counter = state.get("confirmed_today")
    if not isinstance(counter, int) or isinstance(counter, bool):
        problems.append("confirmed_today_not_an_int")
    elif day is not None and day == state.get("day") \
            and counter != len(receipts):
        problems.append(
            f"confirmed_today_mismatch:counter={counter}"
            f":receipts={len(receipts)}")
    attempts = state.get("attempts")
    if not isinstance(attempts, int) or isinstance(attempts, bool):
        problems.append("attempts_not_an_int")
    elif isinstance(counter, int) and attempts < counter:
        problems.append(
            f"attempts_below_confirmed:attempts={attempts}"
            f":confirmed={counter}")
    for package_id in pending:
        if package_id in published:
            problems.append(f"pending_also_published:{package_id}")
    if state.get("blocked_until") or state.get("quota_reason"):
        problems.append(
            "quota_block_present:"
            f"{state.get('quota_reason') or state.get('blocked_until')}")

    return {
        "report_only": True,
        "publisher_eligible": False,
        "clean": not problems,
        "problems": problems,
        "day": day,
        "confirmed_receipts": receipts,
        "confirmed_shorts": confirmed_shorts,
        "confirmed_long": confirmed_long,
        "pending_count": len(pending),
        "counter_confirmed_today": counter if isinstance(counter, int) else None,
        "counter_attempts": attempts if isinstance(attempts, int) else None,
    }
