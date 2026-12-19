"""Compare-and-swap append for a GitHub Git ref using non-forced ref updates.

The adapter is responsible for authenticated Git Database API calls. The
append routine creates an immutable commit whose sole parent is the exact
observed ref commit, then advances the branch with force=False. GitHub rejects
a stale/non-fast-forward update, preventing lost journal updates across runs.
This module never uploads media or changes the astra-state branch.
"""
from __future__ import annotations
import json
import re
from typing import Any, Protocol
from astra_v2.caption_lane_serial_handoff import canonical_journal_digest
from astra_v2.caption_lane_serial_journal import append_journal_event, validate_serial_journal

REPOSITORY = "lokeshpuri9779-alt/media-utils"
BRANCH = "astra-caption-journal"
JOURNAL_PATH = "serial-journal.json"
_COMMIT = re.compile(r"[0-9a-f]{40}")

class GitRefAdapter(Protocol):
    def read_ref(self, branch: str) -> str: ...
    def read_commit(self, commit_sha: str) -> dict[str, Any]: ...
    def read_journal(self, commit_sha: str, path: str) -> dict[str, Any]: ...
    def create_blob(self, content: str) -> str: ...
    def create_tree(self, base_tree_sha: str, path: str, blob_sha: str) -> str: ...
    def create_commit(self, message: str, tree_sha: str, parent_sha: str) -> str: ...
    def update_ref(self, branch: str, commit_sha: str, *, force: bool) -> str: ...

def append_event_github_cas(
    adapter: GitRefAdapter, *, expected_ref_sha: str, expected_journal_digest: str,
    event: str, lane: str, candidate_id: str, **fields: Any,
) -> dict[str, Any]:
    """Append one event; stale branch updates fail rather than overwrite history."""
    if not isinstance(expected_ref_sha, str) or not _COMMIT.fullmatch(expected_ref_sha):
        raise ValueError("github_cas_expected_ref_invalid")
    observed = adapter.read_ref(BRANCH)
    if observed != expected_ref_sha:
        raise ValueError("github_cas_ref_changed_before_read")
    journal = adapter.read_journal(observed, JOURNAL_PATH)
    validate_serial_journal(journal)
    before_digest = canonical_journal_digest(journal)
    if before_digest != expected_journal_digest:
        raise ValueError("github_cas_journal_digest_conflict")
    updated = append_journal_event(
        journal, event=event, lane=lane, candidate_id=candidate_id, **fields
    )
    commit_meta = adapter.read_commit(observed)
    base_tree = commit_meta.get("tree_sha")
    if not isinstance(base_tree, str) or not _COMMIT.fullmatch(base_tree):
        raise ValueError("github_cas_base_tree_invalid")
    serialized = json.dumps(updated, sort_keys=True, indent=2, ensure_ascii=False) + chr(10)
    blob_sha = adapter.create_blob(serialized)
    if not isinstance(blob_sha, str) or not _COMMIT.fullmatch(blob_sha):
        raise ValueError("github_cas_blob_sha_invalid")
    tree_sha = adapter.create_tree(base_tree, JOURNAL_PATH, blob_sha)
    if not isinstance(tree_sha, str) or not _COMMIT.fullmatch(tree_sha):
        raise ValueError("github_cas_tree_sha_invalid")
    commit_sha = adapter.create_commit(
        "ASTRA: append serial journal event", tree_sha, observed
    )
    if not isinstance(commit_sha, str) or not _COMMIT.fullmatch(commit_sha):
        raise ValueError("github_cas_commit_sha_invalid")
    try:
        advanced_to = adapter.update_ref(BRANCH, commit_sha, force=False)
    except Exception as exc:
        raise ValueError("github_cas_ref_update_conflict") from exc
    if advanced_to != commit_sha:
        raise ValueError("github_cas_ref_update_unconfirmed")
    result = validate_serial_journal(updated)
    return {
        "repository": REPOSITORY,
        "branch": BRANCH,
        "previous_ref_sha": observed,
        "new_ref_sha": commit_sha,
        "journal_digest": canonical_journal_digest(updated),
        "event_count": result["event_count"],
        "completed_lanes": result["completed_lanes"],
        "force_update": False,
        "publication_authorized": False,
        "upload_called": False,
    }
