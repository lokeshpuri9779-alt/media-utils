"""Fail-closed YouTube Data API quota-unit ledger (local, additive).

Roadmap item A7 (``MONETISATION_AUTOMATION_ROADMAP.md`` section 3): a
quota-unit ledger keyed by Pacific date + credential, so automation fails
closed *before* a publish attempt instead of erroring mid-publish.

Bucket model (roadmap section 1.4, secondary sources reading Google's quota
docs, Nov 2026 -- verify against the project's own Cloud console quota page
before relying on these numbers; limits are constructor parameters so a
verified console value can replace the defaults without code changes):

* ``videos.insert``: own bucket, 100 calls/day.
* ``search.list``: own bucket, 100 calls/day.
* Everything else: 10,000 shared units/day (thumbnail/playlist/update
  ~50 each, captions ~400).

Safety properties:

* Unknown methods raise instead of being guessed at (fail-closed).
* A corrupt, wrong-version, or wrong-credential ledger file raises instead
  of silently resetting the day's spend -- the same rule as
  ``read_state_strict`` for publisher state.
* Reservations count against the bucket immediately.  Only an explicitly
  *released* reservation (the API call provably never happened) frees its
  units; committed and indeterminate reservations stay spent, mirroring the
  no-retry-on-indeterminate-upload rule.
* Writes are atomic (temp file + fsync + rename + directory fsync).

This module grants no publishing approval and performs no network calls.
It only accounts for quota a caller is about to spend.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SCHEMA_VERSION = 1
PACIFIC = ZoneInfo("America/Los_Angeles")

# method -> (bucket, cost).  Costs for shared-bucket methods are units;
# dedicated buckets count calls.
METHOD_COSTS = {
    "videos.insert": ("uploads", 1),
    "search.list": ("search", 1),
    "thumbnails.set": ("shared", 50),
    "videos.update": ("shared", 50),
    "videos.delete": ("shared", 50),
    "playlistItems.insert": ("shared", 50),
    "playlists.insert": ("shared", 50),
    "captions.insert": ("shared", 400),
    "captions.update": ("shared", 400),
    "videos.list": ("shared", 1),
    "channels.list": ("shared", 1),
    "playlists.list": ("shared", 1),
    "playlistItems.list": ("shared", 1),
}

DEFAULT_LIMITS = {"uploads": 100, "search": 100, "shared": 10_000}

RESERVED = "reserved"
COMMITTED = "committed"
RELEASED = "released"
INDETERMINATE = "indeterminate"


class QuotaLedgerError(RuntimeError):
    """Ledger is unreadable/inconsistent or the request is invalid."""


class QuotaExhausted(QuotaLedgerError):
    """Reserving would exceed the bucket's daily limit."""


def pacific_date(now: datetime | None = None) -> str:
    """Quota day key: the calendar date in America/Los_Angeles."""
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        raise QuotaLedgerError("now must be timezone-aware")
    return moment.astimezone(PACIFIC).date().isoformat()


class QuotaLedger:
    """One ledger file per credential label; spend keyed by Pacific date."""

    def __init__(self, path, credential_id: str, limits: dict | None = None):
        if not isinstance(credential_id, str) or not credential_id.strip():
            raise QuotaLedgerError("credential_id must be a non-empty label")
        self.path = Path(path)
        self.credential_id = credential_id
        self.limits = dict(DEFAULT_LIMITS)
        if limits:
            for bucket, limit in limits.items():
                if bucket not in DEFAULT_LIMITS:
                    raise QuotaLedgerError(f"unknown bucket: {bucket!r}")
                if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
                    raise QuotaLedgerError(f"invalid limit for {bucket}: {limit!r}")
                self.limits[bucket] = limit
        self._state = self._load()

    # -- persistence -----------------------------------------------------
    def _load(self) -> dict:
        if not self.path.exists():
            return {"version": SCHEMA_VERSION,
                    "credential_id": self.credential_id, "days": {}}
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise QuotaLedgerError(
                f"quota ledger unreadable, refusing to reset spend: {exc}"
            ) from exc
        if not isinstance(state, dict) or state.get("version") != SCHEMA_VERSION:
            raise QuotaLedgerError("quota ledger has unsupported schema version")
        if state.get("credential_id") != self.credential_id:
            raise QuotaLedgerError(
                "quota ledger belongs to a different credential; "
                "refusing to share or reset it")
        if not isinstance(state.get("days"), dict):
            raise QuotaLedgerError("quota ledger days must be an object")
        return state

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent),
                                   prefix=self.path.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self._state, handle, indent=2, sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        dir_fd = os.open(str(self.path.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)

    # -- accounting ------------------------------------------------------
    def _day(self, day: str) -> dict:
        return self._state["days"].setdefault(day, {"reservations": {}})

    def spent(self, day: str, bucket: str) -> int:
        reservations = self._state["days"].get(day, {}).get("reservations", {})
        return sum(r["cost"] for r in reservations.values()
                   if r["bucket"] == bucket and r["status"] != RELEASED)

    def summary(self, day: str | None = None, now: datetime | None = None) -> dict:
        day = day or pacific_date(now)
        return {
            "credential_id": self.credential_id,
            "pacific_date": day,
            "buckets": {
                bucket: {"spent": self.spent(day, bucket),
                         "limit": limit,
                         "remaining": limit - self.spent(day, bucket)}
                for bucket, limit in sorted(self.limits.items())
            },
            "publisher_eligible": False,
        }

    def reserve(self, method: str, now: datetime | None = None,
                reservation_id: str | None = None) -> dict:
        if method not in METHOD_COSTS:
            raise QuotaLedgerError(
                f"unknown method {method!r}; refusing to guess its quota cost")
        bucket, cost = METHOD_COSTS[method]
        day = pacific_date(now)
        if self.spent(day, bucket) + cost > self.limits[bucket]:
            raise QuotaExhausted(
                f"{bucket} bucket exhausted for {day}: "
                f"{self.spent(day, bucket)}/{self.limits[bucket]} spent, "
                f"{method} needs {cost}")
        rid = reservation_id or uuid.uuid4().hex
        reservations = self._day(day)["reservations"]
        if rid in reservations:
            raise QuotaLedgerError(f"duplicate reservation id: {rid!r}")
        record = {"method": method, "bucket": bucket, "cost": cost,
                  "status": RESERVED, "pacific_date": day}
        reservations[rid] = record
        self._save()
        return {"reservation_id": rid, **record}

    def _transition(self, reservation_id: str, status: str) -> dict:
        for day_state in self._state["days"].values():
            record = day_state.get("reservations", {}).get(reservation_id)
            if record is None:
                continue
            if record["status"] != RESERVED:
                raise QuotaLedgerError(
                    f"reservation {reservation_id!r} is {record['status']}; "
                    "only a reserved reservation can change state, and "
                    "committed/indeterminate spend is never freed")
            record["status"] = status
            self._save()
            return {"reservation_id": reservation_id, **record}
        raise QuotaLedgerError(f"unknown reservation id: {reservation_id!r}")

    def commit(self, reservation_id: str) -> dict:
        """The API call happened; its units stay spent."""
        return self._transition(reservation_id, COMMITTED)

    def release(self, reservation_id: str) -> dict:
        """The API call provably never happened; free its units."""
        return self._transition(reservation_id, RELEASED)

    def mark_indeterminate(self, reservation_id: str) -> dict:
        """Outcome unknown; units stay spent (fail-closed)."""
        return self._transition(reservation_id, INDETERMINATE)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ledger", required=True, help="ledger JSON path")
    parser.add_argument("--credential", required=True,
                        help="credential label this ledger belongs to")
    sub = parser.add_subparsers(dest="command", required=True)
    reserve = sub.add_parser("reserve")
    reserve.add_argument("--method", required=True)
    for name in ("commit", "release", "indeterminate"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--reservation-id", required=True)
    sub.add_parser("summary")
    args = parser.parse_args(argv)
    try:
        ledger = QuotaLedger(args.ledger, args.credential)
        if args.command == "reserve":
            result = ledger.reserve(args.method)
        elif args.command == "summary":
            result = ledger.summary()
        elif args.command == "indeterminate":
            result = ledger.mark_indeterminate(args.reservation_id)
        else:
            result = getattr(ledger, args.command)(args.reservation_id)
    except QuotaLedgerError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
