"""Build review-gated pull-request proposals for serial journal events."""
from __future__ import annotations
import json
import re
from typing import Any
from astra_v2.caption_lane_serial_handoff import canonical_journal_digest
from astra_v2.caption_lane_serial_journal import append_journal_event, validate_serial_journal

REPOSITORY = "lokeshpuri9779-alt/media-utils"
BASE_BRANCH = "astra-caption-journal"
JOURNAL_PATH = "serial-journal.json"
_SHA = re.compile(r"[0-9a-f]{40}")
_EVENT = re.compile(r"[a-z][a-z0-9_]{0,63}")
_LANE = re.compile(r"[a-z][a-z0-9_]{0,63}")


def build_journal_pr_proposal(journal: dict[str, Any], *, expected_base_sha: str,
                              event: str, lane: str, candidate_id: str,
                              fields: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate one append and return PR proposal material without writing."""
    if not isinstance(expected_base_sha, str) or not _SHA.fullmatch(expected_base_sha):
        raise ValueError("journal_pr_expected_base_sha_invalid")
    if not isinstance(event, str) or not _EVENT.fullmatch(event):
        raise ValueError("journal_pr_event_invalid")
    if not isinstance(lane, str) or not _LANE.fullmatch(lane):
        raise ValueError("journal_pr_lane_invalid")
    if (not isinstance(candidate_id, str) or not candidate_id.strip()
            or len(candidate_id) > 256 or any(ord(ch) < 32 for ch in candidate_id)):
        raise ValueError("journal_pr_candidate_id_invalid")
    if fields is not None and not isinstance(fields, dict):
        raise ValueError("journal_pr_fields_must_be_object")

    before = validate_serial_journal(journal)
    before_digest = canonical_journal_digest(journal)
    proposed = append_journal_event(journal, event=event, lane=lane,
                                    candidate_id=candidate_id, **(fields or {}))
    after = validate_serial_journal(proposed)
    after_digest = canonical_journal_digest(proposed)
    branch = "astra-journal-proposal/" + before_digest[:12] + "-" + after_digest[:16]
    body = chr(10).join((
        "## Proposed serial journal transition", "",
        f"- Repository: {REPOSITORY}",
        f"- Base branch: {BASE_BRANCH}",
        f"- Expected base commit: {expected_base_sha}",
        f"- Journal path: {JOURNAL_PATH}",
        f"- Event: {event}", f"- Lane: {lane}",
        f"- Candidate: {candidate_id}",
        f"- Previous journal digest: {before_digest}",
        f"- Proposed journal digest: {after_digest}",
        f"- Event count: {before['event_count']} -> {after['event_count']}", "",
        "Merge requires the caption-contracts status check and human review.",
        "After merge, read back the protected base branch and verify the exact",
        "journal digest before continuing. This proposal does not authorize",
        "or perform a YouTube upload.",
    ))
    content = json.dumps(proposed, sort_keys=True, indent=2, ensure_ascii=False) + chr(10)
    return {
        "schema": "astra.caption.serial_journal_pr_proposal.v1",
        "repository": REPOSITORY, "base_branch": BASE_BRANCH,
        "expected_base_sha": expected_base_sha, "head_branch": branch,
        "journal_path": JOURNAL_PATH, "title": f"ASTRA journal: {event} for {lane}",
        "body": body, "before_digest": before_digest,
        "proposed_digest": after_digest, "proposed_event_count": after["event_count"],
        "proposed_completed_lanes": after["completed_lanes"], "journal_content": content,
        "write_performed": False, "pull_request_created": False,
        "publication_authorized": False, "upload_called": False,
    }
