"""Pure append-only journal validator for resumable serial lane orchestration.

No I/O, signing, upload, or state mutation occurs in this module.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from astra_v2.caption_lane_batch_state import LANES

SCHEMA = "astra.caption.nine_lane_serial_journal.v1"
GENESIS = "0" * 64
_SHA256 = re.compile(r"[0-9a-f]{64}")
_ALLOWED_EVENTS = {
    "item_accepted",
    "upload_attempt_consumed",
    "upload_result_indeterminate",
    "public_processed_confirmed",
    "state_reconciliation_confirmed",
    "item_stopped",
}


def _canonical_hash(record: dict[str, Any]) -> str:
    payload = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_serial_journal(journal: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(journal, dict) or journal.get("schema") != SCHEMA:
        raise ValueError("serial_journal_schema_invalid")
    events = journal.get("events")
    if not isinstance(events, list):
        raise ValueError("serial_journal_events_invalid")

    previous_hash = GENESIS
    item_state: dict[str, str] = {}
    item_lane: dict[str, str] = {}
    item_candidate: dict[str, str] = {}
    attempt_consumed: set[str] = set()
    completed_lanes: list[str] = []

    for index, event in enumerate(events):
        if not isinstance(event, dict):
            raise ValueError("serial_journal_event_invalid")
        if event.get("sequence") != index:
            raise ValueError("serial_journal_sequence_invalid")
        if event.get("previous_hash") != previous_hash:
            raise ValueError("serial_journal_chain_invalid")
        supplied_hash = event.get("event_hash")
        body = {k: v for k, v in event.items() if k != "event_hash"}
        expected_hash = _canonical_hash(body)
        if not isinstance(supplied_hash, str) or not _SHA256.fullmatch(supplied_hash) or supplied_hash != expected_hash:
            raise ValueError("serial_journal_event_hash_invalid")
        kind = event.get("event")
        if kind not in _ALLOWED_EVENTS:
            raise ValueError("serial_journal_event_type_invalid")
        lane = event.get("lane")
        candidate = event.get("candidate_id")
        if not isinstance(lane, str) or lane not in LANES or not isinstance(candidate, str) or not candidate.strip():
            raise ValueError("serial_journal_identity_invalid")
        key = candidate
        current = item_state.get(key, "not_started")
        if lane in completed_lanes and current == "not_started":
            raise ValueError("serial_journal_lane_already_completed")
        if kind == "item_accepted":
            expected_lane = LANES[len(completed_lanes)] if len(completed_lanes) < len(LANES) else None
            if current != "not_started" or lane != expected_lane or candidate in item_candidate.values():
                raise ValueError("serial_journal_item_acceptance_invalid")
            item_lane[key] = lane
            item_candidate[key] = candidate
            item_state[key] = "accepted"
        else:
            if item_lane.get(key) != lane:
                raise ValueError("serial_journal_unknown_item")
            if current in ("stopped", "reconciled"):
                raise ValueError("serial_journal_terminal_item_mutation")
            if kind == "upload_attempt_consumed":
                if current != "accepted" or key in attempt_consumed:
                    raise ValueError("serial_journal_upload_retry_forbidden")
                attempt_consumed.add(key)
                item_state[key] = "attempt_consumed"
            elif kind == "upload_result_indeterminate":
                if current != "attempt_consumed":
                    raise ValueError("serial_journal_indeterminate_transition_invalid")
                item_state[key] = "stopped"
            elif kind == "public_processed_confirmed":
                if current != "attempt_consumed" or not event.get("video_id") or event.get("privacy_status") != "public" or event.get("processing_status") != "processed":
                    raise ValueError("serial_journal_public_confirmation_invalid")
                item_state[key] = "public_processed"
            elif kind == "state_reconciliation_confirmed":
                if current != "public_processed" or event.get("state_commit_before") == event.get("state_commit_after"):
                    raise ValueError("serial_journal_reconciliation_invalid")
                before, after = event.get("state_commit_before"), event.get("state_commit_after")
                if not isinstance(before, str) or not re.fullmatch(r"[0-9a-f]{40}", before) or not isinstance(after, str) or not re.fullmatch(r"[0-9a-f]{40}", after):
                    raise ValueError("serial_journal_reconciliation_commit_invalid")
                item_state[key] = "reconciled"
                completed_lanes.append(lane)
            elif kind == "item_stopped":
                if current not in ("accepted", "attempt_consumed", "public_processed"):
                    raise ValueError("serial_journal_stop_transition_invalid")
                item_state[key] = "stopped"

        previous_hash = supplied_hash

    return {
        "schema": SCHEMA,
        "event_count": len(events),
        "last_event_hash": previous_hash,
        "completed_lanes": completed_lanes,
        "active_items": {candidate: state for candidate, state in item_state.items() if state not in ("reconciled", "stopped")},
        "stopped_items": [candidate for candidate, state in item_state.items() if state == "stopped"],
        "publication_authorized": False,
        "upload_called": False,
    }


def append_journal_event(journal: dict[str, Any], *, event: str, lane: str, candidate_id: str, **fields: Any) -> dict[str, Any]:
    """Return a new journal with one hash-chained event; caller must persist safely."""
    validated = validate_serial_journal(journal)
    reserved = {"sequence", "previous_hash", "event", "lane", "candidate_id", "event_hash"}
    if reserved.intersection(fields):
        raise ValueError("serial_journal_reserved_field_override")
    body = {
        **fields,
        "sequence": validated["event_count"],
        "previous_hash": validated["last_event_hash"],
        "event": event,
        "lane": lane,
        "candidate_id": candidate_id,
    }
    entry = {**body, "event_hash": _canonical_hash(body)}
    updated = {**journal, "events": [*journal["events"], entry]}
    validate_serial_journal(updated)
    return updated
