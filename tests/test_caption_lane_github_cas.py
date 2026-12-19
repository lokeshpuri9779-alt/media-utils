import unittest
from astra_v2.caption_lane_serial_handoff import canonical_journal_digest
from astra_v2.caption_lane_serial_journal import SCHEMA, append_journal_event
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
    def assert_branch_protection(self):
        return None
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

    def test_append_fails_before_reading_ref_when_branch_protection_is_missing(self):
        class Unprotected(FakeGitHub):
            def assert_branch_protection(self):
                raise ValueError("github_cas_branch_protection_force_push_not_blocked")
        api = Unprotected()
        with self.assertRaisesRegex(ValueError, "force_push_not_blocked"):
            append_event_github_cas(api, expected_ref_sha=api.ref,
                expected_journal_digest=canonical_journal_digest(api.journal),
                event="item_accepted", lane="brain_puzzle", candidate_id="c1")
        self.assertIsNone(api.pending_journal)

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

class GitHubCLIAdapterTests(unittest.TestCase):
    def test_adapter_accepts_only_required_branch_protection_policy(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from astra_v2.caption_lane_github_cas import GitHubCLIAdapter
        import json
        valid = {"required_pull_request_reviews": {},
                 "allow_force_pushes": {"enabled": False},
                 "allow_deletions": {"enabled": False},
                 "required_status_checks": {"contexts": ["caption-contracts"]}}
        api = GitHubCLIAdapter()
        with patch("subprocess.run", return_value=SimpleNamespace(
            returncode=0, stdout=json.dumps(valid), stderr="")):
            api.assert_branch_protection()
        invalid = dict(valid)
        invalid["allow_force_pushes"] = {"enabled": True}
        with patch("subprocess.run", return_value=SimpleNamespace(
            returncode=0, stdout=json.dumps(invalid), stderr="")):
            with self.assertRaisesRegex(ValueError, "force_push_not_blocked"):
                api.assert_branch_protection()

    def test_adapter_rejects_other_repository_and_branch(self):
        from astra_v2.caption_lane_github_cas import GitHubCLIAdapter
        with self.assertRaisesRegex(ValueError, "repository_not_allowed"):
            GitHubCLIAdapter("someone/else")
        api = GitHubCLIAdapter()
        with self.assertRaisesRegex(ValueError, "branch_not_allowed"):
            api.read_ref("main")

    def test_adapter_posts_only_non_forced_ref_update(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from astra_v2.caption_lane_github_cas import GitHubCLIAdapter
        api = GitHubCLIAdapter()
        responses = [
            {"required_pull_request_reviews": {}, "allow_force_pushes": {"enabled": False},
             "allow_deletions": {"enabled": False},
             "required_status_checks": {"contexts": ["caption-contracts"]}},
            {"object": {"sha": "b" * 40}},
            {"path": "serial-journal.json", "type": "file", "encoding": "base64", "content": __import__("base64").b64encode(
                __import__("json").dumps(genesis()).encode()).decode()},
            {"sha": "b" * 40, "tree": {"sha": "c" * 40}},
            {"sha": "e" * 40},
            {"sha": "f" * 40, "tree": [{"path": "serial-journal.json", "mode": "100644", "type": "blob", "sha": "e" * 40}]},
            {"sha": "d" * 40, "parents": [{"sha": "b" * 40}]},
            {"object": {"sha": "d" * 40}},
            {"object": {"sha": "d" * 40}},
            {"path": "serial-journal.json", "type": "file", "encoding": "base64", "content": __import__("base64").b64encode(
                __import__("json").dumps(append_journal_event(
                    genesis(), event="item_accepted", lane="brain_puzzle", candidate_id="c1"
                )).encode()).decode()},
        ]
        calls = []
        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            import json
            return SimpleNamespace(returncode=0, stdout=json.dumps(responses.pop(0)), stderr="")
        with patch("subprocess.run", side_effect=fake_run):
            result = append_event_github_cas(api, expected_ref_sha="b" * 40,
                expected_journal_digest=canonical_journal_digest(genesis()),
                event="item_accepted", lane="brain_puzzle", candidate_id="c1")
        self.assertEqual(result["new_ref_sha"], "d" * 40)
        patch_call = next(call for call in calls if "PATCH" in call[0])
        self.assertIn("PATCH", patch_call[0])
        payload = __import__("json").loads(patch_call[1]["input"])
        self.assertIs(payload["force"], False)
        self.assertEqual(payload["sha"], "d" * 40)




    def test_adapter_rejects_journal_path_mismatch(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from astra_v2.caption_lane_github_cas import GitHubCLIAdapter, JOURNAL_PATH
        api = GitHubCLIAdapter()
        def fake_run(command, **kwargs):
            import json
            return SimpleNamespace(returncode=0, stdout=json.dumps({
                "path": "other.json", "type": "file", "encoding": "base64",
                "content": __import__("base64").b64encode(b'{}').decode(),
            }), stderr="")
        with patch("subprocess.run", side_effect=fake_run):
            with self.assertRaisesRegex(ValueError, "journal_content_invalid"):
                api.read_journal("b" * 40, JOURNAL_PATH)

    def test_adapter_rejects_commit_response_identity_mismatch(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from astra_v2.caption_lane_github_cas import GitHubCLIAdapter
        api = GitHubCLIAdapter()
        def fake_run(command, **kwargs):
            import json
            return SimpleNamespace(returncode=0,
                stdout=json.dumps({"sha": "9" * 40, "tree": {"sha": "c" * 40}}), stderr="")
        with patch("subprocess.run", side_effect=fake_run):
            with self.assertRaisesRegex(ValueError, "commit_identity_mismatch"):
                api.read_commit("b" * 40)

    def test_adapter_rejects_tree_entry_response_mismatch(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from astra_v2.caption_lane_github_cas import GitHubCLIAdapter, JOURNAL_PATH
        api = GitHubCLIAdapter()
        def fake_run(command, **kwargs):
            import json
            return SimpleNamespace(returncode=0, stdout=json.dumps({
                "sha": "f" * 40,
                "tree": [{"path": "other.json", "mode": "100644",
                          "type": "blob", "sha": "e" * 40}],
            }), stderr="")
        with patch("subprocess.run", side_effect=fake_run):
            with self.assertRaisesRegex(ValueError, "tree_entry_response_mismatch"):
                api.create_tree("c" * 40, JOURNAL_PATH, "e" * 40)

    def test_adapter_rejects_created_commit_with_wrong_parent(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from astra_v2.caption_lane_github_cas import GitHubCLIAdapter
        api = GitHubCLIAdapter()
        responses = [
            {"required_pull_request_reviews": {}, "allow_force_pushes": {"enabled": False},
             "allow_deletions": {"enabled": False},
             "required_status_checks": {"contexts": ["caption-contracts"]}},
            {"object": {"sha": "b" * 40}},
            {"path": "serial-journal.json", "type": "file", "encoding": "base64", "content": __import__("base64").b64encode(
                __import__("json").dumps(genesis()).encode()).decode()},
            {"sha": "b" * 40, "tree": {"sha": "c" * 40}},
            {"sha": "e" * 40},
            {"sha": "f" * 40, "tree": [{"path": "serial-journal.json", "mode": "100644", "type": "blob", "sha": "e" * 40}]},
            {"sha": "d" * 40, "parents": [{"sha": "9" * 40}]},
        ]
        def fake_run(command, **kwargs):
            import json
            return SimpleNamespace(returncode=0, stdout=json.dumps(responses.pop(0)), stderr="")
        with patch("subprocess.run", side_effect=fake_run):
            with self.assertRaisesRegex(ValueError, "commit_parent_response_mismatch"):
                append_event_github_cas(api, expected_ref_sha="b" * 40,
                    expected_journal_digest=canonical_journal_digest(genesis()),
                    event="item_accepted", lane="brain_puzzle", candidate_id="c1")

    def test_adapter_rejects_force_true(self):
        from astra_v2.caption_lane_github_cas import GitHubCLIAdapter, BRANCH
        api = GitHubCLIAdapter()
        with self.assertRaisesRegex(ValueError, "arguments_invalid"):
            api.update_ref(BRANCH, "d" * 40, force=True)

    def test_post_update_ref_mismatch_fails_closed(self):
        class MovingRef(FakeGitHub):
            def __init__(self):
                super().__init__()
                self.reads = 0
            def read_ref(self, branch):
                self.reads += 1
                if self.reads >= 2:
                    return "9" * 40
                return super().read_ref(branch)
        api = MovingRef()
        with self.assertRaisesRegex(ValueError, "post_update_ref_readback_mismatch"):
            append_event_github_cas(api, expected_ref_sha=api.ref,
                expected_journal_digest=canonical_journal_digest(api.journal),
                event="item_accepted", lane="brain_puzzle", candidate_id="c1")

    def test_post_update_journal_mismatch_fails_closed(self):
        class WrongJournal(FakeGitHub):
            def read_journal(self, sha, path):
                journal = super().read_journal(sha, path)
                if sha == self.commit:
                    return genesis()
                return journal
        api = WrongJournal()
        with self.assertRaisesRegex(ValueError, "post_update_journal_readback_mismatch"):
            append_event_github_cas(api, expected_ref_sha=api.ref,
                expected_journal_digest=canonical_journal_digest(api.journal),
                event="item_accepted", lane="brain_puzzle", candidate_id="c1")

