"""Pure policy and durable state for the ASTRA V2 publisher."""
import copy
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
PACIFIC = ZoneInfo("America/Los_Angeles")
STATE_FILE = Path("astra_v2_state.json")
REPORT_FILE = Path("runtime-health/astra-v2-report.json")
QUOTA_REASONS = {"quotaExceeded", "uploadLimitExceeded", "dailyLimitExceeded", "userRateLimitExceeded"}

# Queue-reliability TTLs. A transfer reservation is expected to resolve in
# minutes (the warehouse lease is one hour); six hours is generous headroom
# before its outcome must be treated as indeterminate. A pending upload gets
# three days of YouTube processing/reconciliation before dead-lettering.
# Expiry NEVER makes a job retryable: dead-lettered reservations stay as
# tombstones in ``reserved`` so the content ID remains duplicate-blocked
# until an operator reconciles it against YouTube by hand.
RESERVATION_TTL_SECONDS = 6 * 60 * 60
PENDING_TTL_SECONDS = 72 * 60 * 60
_DICT_BUCKETS = ("published", "pending", "reserved", "needs_review", "dead_letter")
# Attempt-ledger outcomes after which no transfer can still be in flight.
_TERMINAL_ATTEMPT_OUTCOMES = {
    "accepted", "indeterminate", "indeterminate_dead_lettered",
    "rejected_quota", "rejected_error",
}
_MAX_TERMINAL_LEDGER_ENTRIES = 200


def utcnow():
    return datetime.now(timezone.utc)


def parse_time(raw):
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone(timezone.utc) if raw else None
    except (ValueError, TypeError):
        return None


def read_json(path, fallback=None):
    try:
        result = json.loads(Path(path).read_text(encoding="utf-8"))
        return result if isinstance(result, dict) else (fallback or {})
    except (OSError, ValueError):
        return fallback or {}


def read_state_strict(path):
    """Read publisher state fail-closed.

    A missing file means a genuinely fresh state. A present-but-corrupt,
    non-object, or wrong-version file must never silently reset to a blank
    baseline: that would wipe published/pending/quota-cooldown history and
    could allow duplicate uploads or quota burn. Callers on the publish path
    use this instead of :func:`read_json`.
    """
    path = Path(path)
    if not path.exists():
        return {}
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"publisher_state_unreadable:{path}") from exc
    if not isinstance(result, dict):
        raise RuntimeError(f"publisher_state_not_object:{path}")
    if result and result.get("version") != 2:
        raise RuntimeError(f"publisher_state_version_unsupported:{path}")
    # A malformed bucket must not be silently reset by state_for_day on the
    # publish path: resetting ``reserved``/``published`` would erase the
    # duplicate-upload tombstones. Fail closed instead.
    for bucket in _DICT_BUCKETS:
        if bucket in result and not isinstance(result[bucket], dict):
            raise RuntimeError(f"publisher_state_bucket_malformed:{bucket}:{path}")
    if "attempt_ledger" in result and not isinstance(result["attempt_ledger"], list):
        raise RuntimeError(f"publisher_state_bucket_malformed:attempt_ledger:{path}")
    return result


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Unique tmp name: a fixed ``<name>.tmp`` lets two concurrent writers
    # clobber each other's in-flight file before the atomic replace.
    tmp = path.parent / f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    try:
        with tmp.open("w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        tmp.replace(path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    try:
        dir_fd = os.open(path.parent, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)


def state_for_day(data=None, now=None):
    now = now or utcnow()
    day = now.astimezone(IST).date().isoformat()
    baseline = {
        "version": 2, "day": day, "created_at": now.isoformat(),
        "attempts": 0, "confirmed_today": 0, "last_attempt_at": "", "blocked_until": "",
        "quota_reason": "", "published": {}, "pending": {}, "reserved": {},
        "needs_review": {}, "dead_letter": {}, "attempt_ledger": [],
        "last_outcome": "new", "last_error": "",
    }
    if not isinstance(data, dict) or data.get("version") != 2:
        return baseline
    result = {**baseline, **data}
    if result["day"] != day:
        result.update(day=day, attempts=0, confirmed_today=0)
    # Lenient callers (preload/health) keep the historical reset behaviour;
    # the publish path reads via read_state_strict, which rejects malformed
    # buckets before this normalisation can erase duplicate tombstones.
    for field in _DICT_BUCKETS:
        if not isinstance(result.get(field), dict):
            result[field] = {}
    if not isinstance(result.get("attempt_ledger"), list):
        result["attempt_ledger"] = []
    return result


def _ensure_buckets(state):
    for field in _DICT_BUCKETS:
        if not isinstance(state.get(field), dict):
            state[field] = {}
    if not isinstance(state.get("attempt_ledger"), list):
        state["attempt_ledger"] = []
    return state


def dead_letter_record(state, key, *, kind, reason, record, now=None,
                       content_id=None, video_id=None, expires_at=None):
    """Add an idempotent dead-letter entry; first record wins.

    Dead-lettering is an operator-visibility routing step, never a retry
    signal: every entry carries ``auto_retry: False`` and requires manual
    reconciliation against YouTube before the content ID may be reused.
    """
    _ensure_buckets(state)
    if key in state["dead_letter"]:
        return False
    now = now or utcnow()
    state["dead_letter"][key] = {
        "kind": kind,
        "reason": reason,
        "content_id": content_id,
        "video_id": video_id,
        "expires_at": expires_at,
        "dead_lettered_at": now.isoformat(),
        "auto_retry": False,
        "requires_manual_reconciliation": True,
        "record": copy.deepcopy(record),
    }
    return True


def _prune_attempt_ledger(state):
    ledger = state["attempt_ledger"]
    terminal = [e for e in ledger
                if isinstance(e, dict) and e.get("outcome") in _TERMINAL_ATTEMPT_OUTCOMES]
    excess = len(terminal) - _MAX_TERMINAL_LEDGER_ENTRIES
    if excess <= 0:
        return
    drop = {id(e) for e in terminal[:excess]}
    # Non-terminal (possibly in-flight/indeterminate) entries are never pruned.
    state["attempt_ledger"] = [e for e in ledger if id(e) not in drop]


def begin_upload_attempt(state, content_id, record, *, now=None,
                         ttl_seconds=RESERVATION_TTL_SECONDS):
    """Reserve ``content_id`` and open an attempt-ledger entry pre-upload.

    The caller must durably persist the state (see
    :func:`persist_state_verified`) before starting the transfer. Refuses
    any content ID that is already reserved/published/pending so an
    indeterminate earlier attempt can never be silently re-attempted.
    """
    if not isinstance(content_id, str) or not content_id.strip():
        raise ValueError("content_id_required")
    if ttl_seconds <= 0:
        raise ValueError("invalid_reservation_ttl")
    _ensure_buckets(state)
    pending_ids = {item.get("content_id") for item in state["pending"].values()
                   if isinstance(item, dict)}
    dead_letter_ids = {e.get("content_id") for e in state["dead_letter"].values()
                       if isinstance(e, dict)}
    if (content_id in state["reserved"] or content_id in state["published"]
            or content_id in pending_ids or content_id in dead_letter_ids):
        raise RuntimeError(f"upload_attempt_already_reserved:{content_id}")
    now = now or utcnow()
    attempt_id = uuid.uuid4().hex
    expires_at = now + timedelta(seconds=ttl_seconds)
    reservation = {
        **copy.deepcopy(record),
        "at": now.isoformat(),
        "reserved_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "attempt_id": attempt_id,
        "result": "transfer_pending",
    }
    state["reserved"][content_id] = reservation
    state["attempt_ledger"].append({
        "attempt_id": attempt_id,
        "content_id": content_id,
        "started_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "outcome": "transfer_pending",
        "video_id": None,
    })
    _prune_attempt_ledger(state)
    return attempt_id


def mark_upload_attempt(state, attempt_id, outcome, *, now=None,
                        video_id=None, reason=""):
    """Record the known (or indeterminate) outcome of an upload attempt.

    Indeterminate/rejected outcomes are dead-lettered immediately and the
    reservation tombstone is retained: the content ID stays blocked until
    an operator reconciles it. ``accepted`` only annotates the ledger and
    reservation; confirmation still requires the pending/reconcile path.
    """
    _ensure_buckets(state)
    now = now or utcnow()
    found = False
    content_id = None
    for entry in state["attempt_ledger"]:
        if isinstance(entry, dict) and entry.get("attempt_id") == attempt_id:
            entry["outcome"] = outcome
            entry["updated_at"] = now.isoformat()
            if video_id:
                entry["video_id"] = video_id
            if reason:
                entry["reason"] = str(reason)[:300]
            content_id = entry.get("content_id")
            found = True
    for cid, reservation in state["reserved"].items():
        if isinstance(reservation, dict) and reservation.get("attempt_id") == attempt_id:
            reservation["result"] = outcome
            reservation["outcome_at"] = now.isoformat()
            if video_id:
                reservation["video_id"] = video_id
            content_id = cid
            found = True
            if outcome in ("indeterminate", "rejected_quota", "rejected_error"):
                dead_letter_record(
                    state, f"reserved:{cid}", kind="reserved",
                    reason=f"upload_{outcome}", record=reservation, now=now,
                    content_id=cid, video_id=video_id,
                    expires_at=reservation.get("expires_at"))
    _prune_attempt_ledger(state)
    return found


def persist_state_verified(path, state, *, content_id=None, attempt_id=None,
                           video_id=None):
    """Atomically persist state and verify the reservation survived on disk.

    ``write_json`` already fsyncs the file and its directory; this adds a
    strict read-back so a transfer is only started once the attempt ledger
    entry is provably durable. Any mismatch raises before upload (fail
    closed) rather than risking an unrecorded, duplicate-prone transfer.
    """
    write_json(path, state)
    restored = read_state_strict(path)
    if content_id is not None:
        reservation = (restored.get("reserved") or {}).get(content_id)
        if not isinstance(reservation, dict):
            raise RuntimeError(f"reservation_not_durable:{content_id}")
        if attempt_id is not None and reservation.get("attempt_id") != attempt_id:
            raise RuntimeError(f"reservation_not_durable:{content_id}")
        ledger_ids = {e.get("attempt_id") for e in restored.get("attempt_ledger") or []
                      if isinstance(e, dict)}
        if attempt_id is not None and attempt_id not in ledger_ids:
            raise RuntimeError(f"attempt_ledger_not_durable:{content_id}")
    if video_id is not None:
        pending = (restored.get("pending") or {}).get(video_id)
        if not isinstance(pending, dict):
            raise RuntimeError(f"pending_not_durable:{video_id}")
        if content_id is not None and pending.get("content_id") != content_id:
            raise RuntimeError(f"pending_not_durable:{video_id}")
    return restored


def _expiry_instant(record, timestamp_fields, ttl_seconds):
    expires = parse_time(record.get("expires_at")) if isinstance(record, dict) else None
    if expires:
        return expires
    if isinstance(record, dict):
        for field in timestamp_fields:
            started = parse_time(record.get(field))
            if started:
                return started + timedelta(seconds=ttl_seconds)
    return None


def sweep_stale_jobs(state, *, now=None,
                     reservation_ttl_seconds=RESERVATION_TTL_SECONDS,
                     pending_ttl_seconds=PENDING_TTL_SECONDS,
                     include_pending=True):
    """Dead-letter stale reservations/pending jobs; never requeue them.

    Returns the dead-letter keys newly created. Expired reservations keep
    their ``reserved`` tombstone (result becomes
    ``indeterminate_dead_lettered``) so duplicate protection is unchanged.
    Expired pending/needs-review entries move to ``dead_letter`` with their
    full record preserved for manual reconciliation; their content IDs
    remain blocked via the reservation tombstone. Callers should reconcile
    pending uploads against YouTube *before* sweeping them, so a video that
    finally processed gets confirmed instead of dead-lettered.
    """
    _ensure_buckets(state)
    now = now or utcnow()
    created = []
    pending_ids = {item.get("content_id") for item in state["pending"].values()
                   if isinstance(item, dict)}
    for cid, reservation in list(state["reserved"].items()):
        if cid in state["published"] or cid in pending_ids:
            continue  # outcome is being tracked by the pending/published path
        if not isinstance(reservation, dict):
            if dead_letter_record(state, f"reserved:{cid}", kind="reserved",
                                  reason="reservation_record_malformed",
                                  record=reservation, now=now, content_id=cid):
                created.append(f"reserved:{cid}")
            continue
        if reservation.get("result") == "indeterminate_dead_lettered":
            continue
        if f"reserved:{cid}" in state["dead_letter"]:
            continue  # already routed (e.g. known rejection); first record wins
        expires = _expiry_instant(reservation, ("reserved_at", "at"),
                                  reservation_ttl_seconds)
        if expires is not None and now < expires:
            continue
        reason = ("reservation_timestamp_missing_or_invalid" if expires is None
                  else "reservation_expired_outcome_unknown")
        if reservation.get("result") == "accepted":
            reason = "accepted_without_pending_confirmation"
        reservation["result"] = "indeterminate_dead_lettered"
        reservation["outcome_at"] = now.isoformat()
        attempt_id = reservation.get("attempt_id")
        for entry in state["attempt_ledger"]:
            if isinstance(entry, dict) and entry.get("attempt_id") == attempt_id:
                entry["outcome"] = "indeterminate_dead_lettered"
                entry["updated_at"] = now.isoformat()
        if dead_letter_record(state, f"reserved:{cid}", kind="reserved",
                              reason=reason, record=reservation, now=now,
                              content_id=cid,
                              expires_at=expires.isoformat() if expires else None):
            created.append(f"reserved:{cid}")
    if include_pending:
        for video_id, item in list(state["pending"].items()):
            if not isinstance(item, dict):
                if dead_letter_record(state, f"pending:{video_id}", kind="pending",
                                      reason="pending_record_malformed",
                                      record=item, now=now, video_id=video_id):
                    created.append(f"pending:{video_id}")
                del state["pending"][video_id]
                continue
            expires = _expiry_instant(item, ("uploaded_at",), pending_ttl_seconds)
            if expires is not None and now < expires:
                continue
            reason = ("pending_timestamp_missing_or_invalid" if expires is None
                      else "pending_confirmation_expired")
            if dead_letter_record(state, f"pending:{video_id}", kind="pending",
                                  reason=reason, record=item, now=now,
                                  content_id=item.get("content_id"),
                                  video_id=video_id,
                                  expires_at=expires.isoformat() if expires else None):
                created.append(f"pending:{video_id}")
            del state["pending"][video_id]
        for video_id, item in list(state["needs_review"].items()):
            if not isinstance(item, dict):
                continue
            expires = _expiry_instant(item, ("observed_at",), pending_ttl_seconds)
            if expires is None or now < expires:
                continue
            if dead_letter_record(state, f"needs_review:{video_id}",
                                  kind="needs_review",
                                  reason="needs_review_expired", record=item,
                                  now=now, content_id=item.get("content_id"),
                                  video_id=video_id,
                                  expires_at=expires.isoformat()):
                created.append(f"needs_review:{video_id}")
            del state["needs_review"][video_id]
    _prune_attempt_ledger(state)
    return created


def indeterminate_reservations(state):
    """Content IDs whose upload outcome is unknown and must not be retried."""
    _ensure_buckets(state)
    pending_ids = {item.get("content_id") for item in state["pending"].values()
                   if isinstance(item, dict)}
    return sorted(
        cid for cid, reservation in state["reserved"].items()
        if cid not in state["published"] and cid not in pending_ids
        and (not isinstance(reservation, dict)
             or reservation.get("result") in (
                 "transfer_pending", "indeterminate",
                 "indeterminate_dead_lettered", None))
    )


def due(state, now=None, limit=48, spacing_minutes=25):
    now = now or utcnow()
    cooldown = parse_time(state.get("blocked_until"))
    if cooldown and now < cooldown:
        return False, "quota_cooldown"
    if int(state.get("attempts", 0)) >= limit:
        return False, "daily_cap"
    previous = parse_time(state.get("last_attempt_at"))
    if previous and now - previous < timedelta(minutes=spacing_minutes):
        return False, "min_interval"
    return True, "ready"


def quota_resume(now=None, reason="quotaExceeded"):
    now = now or utcnow()
    local = now.astimezone(PACIFIC)
    next_day = local.date() + timedelta(days=1)
    next_reset = datetime(next_day.year, next_day.month, next_day.day, 0, 20,
                          tzinfo=PACIFIC).astimezone(timezone.utc)
    if reason == "uploadLimitExceeded":
        return max(next_reset, now + timedelta(hours=24))
    return next_reset
