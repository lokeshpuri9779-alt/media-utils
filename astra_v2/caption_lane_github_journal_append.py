"""Disabled-by-default command wrapper for serial GitHub journal appends.

Dry-run is the default and never creates Git objects or updates a ref.
A real append requires both --write and ASTRA_SERIAL_JOURNAL_WRITE=1; the
GitHub adapter then independently verifies branch protection and uses CAS.
This module never authorizes publication or invokes YouTube.
"""
from __future__ import annotations

import argparse
import json
import os
from typing import Any

from astra_v2.caption_lane_github_cas import (
    GitHubCLIAdapter,
    append_event_github_cas,
)
from astra_v2.caption_lane_serial_handoff import canonical_journal_digest
from astra_v2.caption_lane_serial_journal import (
    append_journal_event,
    validate_serial_journal,
)


def prepare_append(
    adapter: Any,
    *,
    event: str,
    lane: str,
    candidate_id: str,
    fields: dict[str, Any] | None = None,
    write: bool = False,
    write_enabled: str | None = None,
) -> dict[str, Any]:
    """Validate a proposed append; persist only with two explicit write gates."""
    if write and write_enabled != "1":
        raise ValueError("serial_journal_write_environment_gate_closed")
    observed_ref = adapter.read_ref("astra-caption-journal")
    journal = adapter.read_journal(observed_ref, "serial-journal.json")
    validate_serial_journal(journal)
    digest = canonical_journal_digest(journal)
    proposed = append_journal_event(
        journal,
        event=event,
        lane=lane,
        candidate_id=candidate_id,
        **(fields or {}),
    )
    if not write:
        result = validate_serial_journal(proposed)
        return {
            "schema": "astra.caption.serial_journal_append_plan.v1",
            "mode": "dry_run",
            "previous_ref_sha": observed_ref,
            "before_digest": digest,
            "proposed_digest": canonical_journal_digest(proposed),
            "event_count": result["event_count"],
            "completed_lanes": result["completed_lanes"],
            "write_performed": False,
            "publication_authorized": False,
            "upload_called": False,
        }
    result = append_event_github_cas(
        adapter,
        expected_ref_sha=observed_ref,
        expected_journal_digest=digest,
        event=event,
        lane=lane,
        candidate_id=candidate_id,
        **(fields or {}),
    )
    return {
        "schema": "astra.caption.serial_journal_append_plan.v1",
        "mode": "write",
        **result,
        "write_performed": True,
        "publication_authorized": False,
        "upload_called": False,
    }



from astra_v2.caption_lane_batch_state import LANES


def plan_next_batch_item(
    journal: dict[str, Any],
    candidates: list[dict[str, str]],
) -> dict[str, Any]:
    """Plan at most the next serial acceptance; never persist or authorize upload."""
    state = validate_serial_journal(journal)
    if not isinstance(candidates, list) or len(candidates) != len(LANES):
        raise ValueError("serial_journal_batch_candidates_must_cover_nine_lanes")
    by_lane: dict[str, str] = {}
    seen_ids: set[str] = set()
    for item in candidates:
        if not isinstance(item, dict):
            raise ValueError("serial_journal_batch_candidate_invalid")
        lane, candidate_id = item.get("lane"), item.get("candidate_id")
        if lane not in LANES or not isinstance(candidate_id, str) or not candidate_id.strip():
            raise ValueError("serial_journal_batch_candidate_identity_invalid")
        if lane in by_lane or candidate_id in seen_ids:
            raise ValueError("serial_journal_batch_candidate_duplicate")
        by_lane[lane] = candidate_id
        seen_ids.add(candidate_id)
    if set(by_lane) != set(LANES):
        raise ValueError("serial_journal_batch_lane_set_invalid")
    if state["stopped_items"]:
        return {
            "schema": "astra.caption.serial_journal_next_item_plan.v1",
            "status": "blocked_stopped_item",
            "event_count": state["event_count"],
            "planned_event": None,
            "write_performed": False,
            "publication_authorized": False,
            "upload_called": False,
        }
    if state["active_items"]:
        return {
            "schema": "astra.caption.serial_journal_next_item_plan.v1",
            "status": "resume_active_item_only",
            "event_count": state["event_count"],
            "active_items": state["active_items"],
            "planned_event": None,
            "write_performed": False,
            "publication_authorized": False,
            "upload_called": False,
        }
    index = len(state["completed_lanes"])
    if index >= len(LANES):
        status = "all_lanes_reconciled"
        proposed = journal
    else:
        lane = LANES[index]
        proposed = append_journal_event(
            journal, event="item_accepted", lane=lane,
            candidate_id=by_lane[lane],
        )
        status = "next_item_acceptance_planned"
    return {
        "schema": "astra.caption.serial_journal_next_item_plan.v1",
        "status": status,
        "next_lane": LANES[index] if index < len(LANES) else None,
        "event_count": validate_serial_journal(proposed)["event_count"],
        "before_digest": canonical_journal_digest(journal),
        "proposed_digest": canonical_journal_digest(proposed),
        "planned_event": proposed["events"][-1] if len(proposed["events"]) > len(journal["events"]) else None,
        "write_performed": False,
        "publication_authorized": False,
        "upload_called": False,
    }

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", required=True)
    parser.add_argument("--lane", required=True)
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument("--fields-json", default="{}")
    parser.add_argument("--write", action="store_true",
                        help="Persist one event; requires ASTRA_SERIAL_JOURNAL_WRITE=1.")
    args = parser.parse_args(argv)
    try:
        fields = json.loads(args.fields_json)
        if not isinstance(fields, dict):
            raise ValueError("serial_journal_fields_must_be_object")
        result = prepare_append(
            GitHubCLIAdapter(),
            event=args.event,
            lane=args.lane,
            candidate_id=args.candidate_id,
            fields=fields,
            write=args.write,
            write_enabled=os.environ.get("ASTRA_SERIAL_JOURNAL_WRITE"),
        )
    except (ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
