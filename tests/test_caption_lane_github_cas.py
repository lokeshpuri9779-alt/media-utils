import unittest
from astra_v2.caption_lane_serial_handoff import canonical_journal_digest
from astra_v2.caption_lane_serial_journal import SCHEMA
from astra_v2.caption_lane_github_cas import append_event_github_cas, BRANCH, JOURNAL_PATH

def genesis():
    return {"schema": SCHEMA, "initial_state_commit": "a" * 40, "events": []}

class FakeGitHub:
    def __init__(self):
        self.ref = "b" * 40
        self.tree = "c" * 40
        self.journal = genesis()
        self.updated_force = None
        self.commit_parent = None
        self.commit = "d" * 40
        self.pending_journal = None
    def read_ref(self, branch):
        assert branch == BRANCH
        return self.ref
    def read_commit(self, sha):
        assert sha == self.ref
        return {"tree_sha": self.tree}
    def read_journal(self, sha, path):
        assert sha == self.ref and path == JOURNAL_PATH
        return self.journal
    def create_blob(self, content):
        import json
        self.pending_journal = json.loads(content)
        return "e" * 40
    def create_tree(self, base_tree_sha, path, blob_sha):
        assert base_tree_sha == self.tree and path == JOURNAL_PATH
        return "f" * 40
    def create_commit(self, message, tree_sha, parent_sha):
        self.commit_parent = parent_sha
        return self.commit
    def update_ref(self, branch, commit_sha, *, force):
        self.updated_force = force
        if self.ref != self.commit_parent:
            raise RuntimeError("non-fast-forward")
        self.ref = commit_sha
        self.journal = self.pending_journal
        return commit_sha

class CaptionLaneGitHubCASTests(unittest.TestCase):
    def test_append_advances_ref_without_force(self):
        api = FakeGitHub()
        result = append_event_github_cas(api, expected_ref_sha=api.ref,
            expected_journal_digest=canonical_journal_digest(api.journal),
            event="item_accepted", lane="brain_puzzle", candidate_id="c1")
        self.assertEqual(result["new_ref_sha"], "d" * 40)
        self.assertEqual(api.commit_parent, "b" * 40)
        self.assertIs(api.updated_force, False)
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])

    def test_stale_expected_ref_is_rejected_before_write(self):
        api = FakeGitHub()
        api.ref = "9" * 40
        with self.assertRaisesRegex(ValueError, "ref_changed_before_read"):
            append_event_github_cas(api, expected_ref_sha="b" * 40,
                expected_journal_digest=canonical_journal_digest(api.journal),
                event="item_accepted", lane="brain_puzzle", candidate_id="c1")

    def test_digest_mismatch_is_rejected(self):
        api = FakeGitHub()
        with self.assertRaisesRegex(ValueError, "journal_digest_conflict"):
            append_event_github_cas(api, expected_ref_sha=api.ref,
                expected_journal_digest="0" * 64,
                event="item_accepted", lane="brain_puzzle", candidate_id="c1")

    def test_non_fast_forward_update_is_conflict_not_retry(self):
        api = FakeGitHub()
        def conflict(branch, sha, *, force):
            api.ref = "9" * 40
            raise RuntimeError("non-fast-forward")
        api.update_ref = conflict
        with self.assertRaisesRegex(ValueError, "ref_update_conflict"):
            append_event_github_cas(api, expected_ref_sha=api.ref,
                expected_journal_digest=canonical_journal_digest(api.journal),
                event="item_accepted", lane="brain_puzzle", candidate_id="c1")

    def test_commit_must_be_based_on_observed_ref(self):
        api = FakeGitHub()
        result = append_event_github_cas(api, expected_ref_sha=api.ref,
            expected_journal_digest=canonical_journal_digest(api.journal),
            event="item_accepted", lane="brain_puzzle", candidate_id="c1")
        self.assertEqual(api.commit_parent, result["previous_ref_sha"])

if __name__ == "__main__":
    unittest.main()
