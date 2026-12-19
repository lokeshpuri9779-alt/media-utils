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
