import unittest

from astra_v2.caption_lane_serial_journal import SCHEMA
from astra_v2.caption_lane_github_journal_append import prepare_append, plan_next_batch_item
from astra_v2.caption_lane_batch_state import LANES


def genesis():
    return {"schema": SCHEMA, "initial_state_commit": "a" * 40, "events": []}


class FakeAdapter:
    def __init__(self):
        self.ref = "b" * 40
        self.journal = genesis()
        self.pending = None
        self.writes = 0
        self.protection_checks = 0

    def read_ref(self, branch):
        assert branch == "astra-caption-journal"
        return self.ref

    def read_journal(self, sha, path):
        assert sha == self.ref and path == "serial-journal.json"
        return self.journal

    def assert_branch_protection(self):
        self.protection_checks += 1

    def read_commit(self, sha):
        return {"tree_sha": "c" * 40}

    def create_blob(self, content):
        import json
        self.pending = json.loads(content)
        return "e" * 40

    def create_tree(self, base_tree_sha, path, blob_sha):
        return "f" * 40

    def create_commit(self, message, tree_sha, parent_sha):
        return "d" * 40

    def update_ref(self, branch, commit_sha, *, force):
        assert force is False
        self.writes += 1
        self.ref = commit_sha
        self.journal = self.pending
        return commit_sha


class CaptionLaneGitHubJournalAppendTests(unittest.TestCase):
    def test_default_dry_run_validates_proposal_without_writing(self):
        adapter = FakeAdapter()
        result = prepare_append(
            adapter, event="item_accepted", lane="brain_puzzle",
            candidate_id="candidate-1",
        )
        self.assertEqual(result["mode"], "dry_run")
        self.assertEqual(result["event_count"], 1)
        self.assertFalse(result["write_performed"])
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])
        self.assertEqual(adapter.writes, 0)
        self.assertEqual(adapter.protection_checks, 0)

    def test_write_requires_explicit_environment_gate(self):
        adapter = FakeAdapter()
        with self.assertRaisesRegex(ValueError, "environment_gate_closed"):
            prepare_append(
                adapter, event="item_accepted", lane="brain_puzzle",
                candidate_id="candidate-1", write=True, write_enabled="0",
            )
        self.assertEqual(adapter.writes, 0)
        self.assertEqual(adapter.protection_checks, 0)

    def test_write_path_uses_protected_nonforced_cas(self):
        adapter = FakeAdapter()
        result = prepare_append(
            adapter, event="item_accepted", lane="brain_puzzle",
            candidate_id="candidate-1", write=True, write_enabled="1",
        )
        self.assertEqual(result["mode"], "write")
        self.assertTrue(result["write_performed"])
        self.assertEqual(adapter.writes, 1)
        self.assertEqual(adapter.protection_checks, 1)
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])


    def test_batch_planner_accepts_only_first_uncompleted_lane(self):
        journal = genesis()
        candidates = [{"lane": lane, "candidate_id": "id-" + lane} for lane in LANES]
        result = plan_next_batch_item(journal, candidates)
        self.assertEqual(result["status"], "next_item_acceptance_planned")
        self.assertEqual(result["next_lane"], LANES[0])
        self.assertEqual(result["planned_event"]["lane"], LANES[0])
        self.assertEqual(result["event_count"], 1)
        self.assertFalse(result["write_performed"])
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])

    def test_batch_planner_refuses_to_skip_an_active_item(self):
        journal = genesis()
        journal = __import__("astra_v2.caption_lane_serial_journal", fromlist=["append_journal_event"]).append_journal_event(
            journal, event="item_accepted", lane=LANES[0], candidate_id="existing"
        )
        candidates = [{"lane": lane, "candidate_id": "id-" + lane} for lane in LANES]
        result = plan_next_batch_item(journal, candidates)
        self.assertEqual(result["status"], "resume_active_item_only")
        self.assertIsNone(result["planned_event"])
        self.assertFalse(result["write_performed"])

    def test_batch_planner_rejects_duplicate_candidate_ids(self):
        candidates = [{"lane": lane, "candidate_id": "same" if lane in LANES[:2] else "id-" + lane} for lane in LANES]
        with self.assertRaisesRegex(ValueError, "candidate_duplicate"):
            plan_next_batch_item(genesis(), candidates)

    def test_batch_planner_rejects_incomplete_lane_set(self):
        candidates = [{"lane": lane, "candidate_id": "id-" + lane} for lane in LANES[:-1]]
        with self.assertRaisesRegex(ValueError, "cover_nine_lanes"):
            plan_next_batch_item(genesis(), candidates)

    def test_invalid_transition_is_rejected_without_writing(self):
        adapter = FakeAdapter()
        with self.assertRaisesRegex(ValueError, "item_acceptance_invalid"):
            prepare_append(
                adapter, event="item_accepted", lane="science_explained",
                candidate_id="candidate-1",
            )
        self.assertEqual(adapter.writes, 0)


if __name__ == "__main__":
    unittest.main()
