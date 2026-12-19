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
    def assert_branch_protection(self) -> None: ...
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
    # Do not even construct Git objects until the exact journal branch policy
    # has been fetched and validated. API permission failures fail closed.
    adapter.assert_branch_protection()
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
    # Confirm both the branch head and the exact persisted journal bytes.
    # If another writer advances the branch before this readback, fail closed;
    # the caller must inspect the branch rather than retrying this event.
    confirmed_ref = adapter.read_ref(BRANCH)
    if confirmed_ref != commit_sha:
        raise ValueError("github_cas_post_update_ref_readback_mismatch")
    persisted = adapter.read_journal(commit_sha, JOURNAL_PATH)
    validate_serial_journal(persisted)
    if canonical_journal_digest(persisted) != canonical_journal_digest(updated):
        raise ValueError("github_cas_post_update_journal_readback_mismatch")
    result = validate_serial_journal(persisted)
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

class GitHubCLIAdapter:
    """GitHub REST adapter using the authenticated GitHub CLI.

    The caller supplies a verified GitHub CLI environment (for example a
    workflow token). API responses are parsed strictly; no shell is involved.
    """

    def __init__(self, repository: str = REPOSITORY) -> None:
        if repository != REPOSITORY:
            raise ValueError("github_cas_repository_not_allowed")
        self.repository = repository

    def _api(self, endpoint: str, *, method: str = "GET", payload: dict[str, Any] | None = None) -> dict[str, Any]:
        import subprocess
        import json as _json
        if not endpoint.startswith("repos/" + self.repository + "/"):
            raise ValueError("github_cas_endpoint_outside_repository")
        command = ["gh", "api", endpoint, "--method", method,
                   "-H", "Accept: application/vnd.github+json",
                   "-H", "X-GitHub-Api-Version: 2022-11-28"]
        data = None
        if payload is not None:
            command.extend(["--input", "-"])
            data = _json.dumps(payload, separators=(",", ":"))
        completed = subprocess.run(
            command, input=data, text=True, capture_output=True, check=False
        )
        if completed.returncode != 0:
            raise RuntimeError("github_api_request_failed:" + str(completed.returncode))
        try:
            value = _json.loads(completed.stdout)
        except _json.JSONDecodeError as exc:
            raise ValueError("github_api_response_invalid_json") from exc
        if not isinstance(value, dict):
            raise ValueError("github_api_response_not_object")
        return value

    def assert_branch_protection(self) -> None:
        """Require server-reported protections before any journal write."""
        value = self._api(
            "repos/" + self.repository + "/branches/" + BRANCH + "/protection"
        )
        if not isinstance(value.get("required_pull_request_reviews"), dict):
            raise ValueError("github_cas_branch_protection_pr_required")
        force = value.get("allow_force_pushes")
        deletion = value.get("allow_deletions")
        if not isinstance(force, dict) or force.get("enabled") is not False:
            raise ValueError("github_cas_branch_protection_force_push_not_blocked")
        if not isinstance(deletion, dict) or deletion.get("enabled") is not False:
            raise ValueError("github_cas_branch_protection_deletion_not_blocked")
        checks = value.get("required_status_checks")
        contexts = checks.get("contexts") if isinstance(checks, dict) else None
        if not isinstance(contexts, list) or "caption-contracts" not in contexts:
            raise ValueError("github_cas_branch_protection_ci_check_missing")

    def read_ref(self, branch: str) -> str:
        if branch != BRANCH:
            raise ValueError("github_cas_branch_not_allowed")
        value = self._api("repos/" + self.repository + "/git/ref/heads/" + BRANCH)
        sha = value.get("object", {}).get("sha")
        if not isinstance(sha, str) or not _COMMIT.fullmatch(sha):
            raise ValueError("github_cas_ref_response_invalid")
        return sha

    def read_commit(self, commit_sha: str) -> dict[str, Any]:
        if not _COMMIT.fullmatch(commit_sha):
            raise ValueError("github_cas_commit_sha_invalid")
        value = self._api("repos/" + self.repository + "/git/commits/" + commit_sha)
        if value.get("sha") != commit_sha:
            raise ValueError("github_cas_commit_identity_mismatch")
        tree_sha = value.get("tree", {}).get("sha")
        if not isinstance(tree_sha, str) or not _COMMIT.fullmatch(tree_sha):
            raise ValueError("github_cas_commit_tree_invalid")
        return {"tree_sha": tree_sha}

    def read_journal(self, commit_sha: str, path: str) -> dict[str, Any]:
        import base64
        if not _COMMIT.fullmatch(commit_sha) or path != JOURNAL_PATH:
            raise ValueError("github_cas_journal_locator_invalid")
        value = self._api("repos/" + self.repository + "/contents/" + JOURNAL_PATH + "?ref=" + commit_sha)
        if (value.get("path") != JOURNAL_PATH or value.get("type") != "file"
                or value.get("encoding") != "base64"
                or not isinstance(value.get("content"), str)):
            raise ValueError("github_cas_journal_content_invalid")
        try:
            encoded = "".join(value["content"].split())
            raw = base64.b64decode(encoded, validate=True)
            journal = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("github_cas_journal_decode_failed") from exc
        if not isinstance(journal, dict):
            raise ValueError("github_cas_journal_not_object")
        return journal

    def create_blob(self, content: str) -> str:
        value = self._api("repos/" + self.repository + "/git/blobs", method="POST",
                          payload={"content": content, "encoding": "utf-8"})
        sha = value.get("sha")
        if not isinstance(sha, str) or not _COMMIT.fullmatch(sha):
            raise ValueError("github_cas_blob_response_invalid")
        return sha

    def create_tree(self, base_tree_sha: str, path: str, blob_sha: str) -> str:
        if path != JOURNAL_PATH or not _COMMIT.fullmatch(base_tree_sha) or not _COMMIT.fullmatch(blob_sha):
            raise ValueError("github_cas_tree_input_invalid")
        value = self._api("repos/" + self.repository + "/git/trees", method="POST",
                          payload={"base_tree": base_tree_sha,
                                   "tree": [{"path": path, "mode": "100644", "type": "blob", "sha": blob_sha}]})
        sha = value.get("sha")
        if not isinstance(sha, str) or not _COMMIT.fullmatch(sha):
            raise ValueError("github_cas_tree_response_invalid")
        entries = value.get("tree")
        if (not isinstance(entries, list) or len(entries) != 1
                or not isinstance(entries[0], dict)
                or entries[0].get("path") != path
                or entries[0].get("mode") != "100644"
                or entries[0].get("type") != "blob"
                or entries[0].get("sha") != blob_sha):
            raise ValueError("github_cas_tree_entry_response_mismatch")
        return sha

    def create_commit(self, message: str, tree_sha: str, parent_sha: str) -> str:
        if not _COMMIT.fullmatch(tree_sha) or not _COMMIT.fullmatch(parent_sha):
            raise ValueError("github_cas_commit_input_invalid")
        value = self._api("repos/" + self.repository + "/git/commits", method="POST",
                          payload={"message": message, "tree": tree_sha, "parents": [parent_sha]})
        sha = value.get("sha")
        if not isinstance(sha, str) or not _COMMIT.fullmatch(sha):
            raise ValueError("github_cas_commit_response_invalid")
        parents = value.get("parents")
        if (not isinstance(parents, list) or len(parents) != 1
                or not isinstance(parents[0], dict)
                or parents[0].get("sha") != parent_sha):
            raise ValueError("github_cas_commit_parent_response_mismatch")
        return sha

    def update_ref(self, branch: str, commit_sha: str, *, force: bool) -> str:
        if branch != BRANCH or force is not False or not _COMMIT.fullmatch(commit_sha):
            raise ValueError("github_cas_ref_update_arguments_invalid")
        value = self._api("repos/" + self.repository + "/git/refs/heads/" + BRANCH,
                          method="PATCH", payload={"sha": commit_sha, "force": False})
        sha = value.get("object", {}).get("sha")
        if not isinstance(sha, str) or not _COMMIT.fullmatch(sha):
            raise ValueError("github_cas_ref_update_response_invalid")
        return sha
