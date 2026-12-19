import json
import unittest
from astra_v2.caption_lane_serial_journal import SCHEMA
from astra_v2.caption_lane_github_journal_pr import build_journal_pr_proposal


def genesis():
    return {"schema": SCHEMA, "initial_state_commit": "a" * 40, "events": []}


class JournalPRProposalTests(unittest.TestCase):
    def test_builds_one_review_gated_proposal_without_writes(self):
        result = build_journal_pr_proposal(genesis(), expected_base_sha="b" * 40,
            event="item_accepted", lane="brain_puzzle", candidate_id="candidate-1")
        journal = json.loads(result["journal_content"])
        self.assertEqual(result["base_branch"], "astra-caption-journal")
        self.assertTrue(result["head_branch"].startswith("astra-journal-proposal/"))
        self.assertEqual(journal["events"][0]["lane"], "brain_puzzle")
        self.assertEqual(result["proposed_event_count"], 1)
        self.assertIn("human review", result["body"])
        self.assertFalse(result["write_performed"])
        self.assertFalse(result["pull_request_created"])
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])

    def test_body_uses_real_line_breaks(self):
        result = build_journal_pr_proposal(genesis(), expected_base_sha="b" * 40,
            event="item_accepted", lane="brain_puzzle", candidate_id="candidate-1")
        self.assertGreater(len(result["body"].splitlines()), 5)
        self.assertNotIn(chr(92) + "n", result["body"])

    def test_deterministic_branch_for_same_base_and_event(self):
        args = dict(expected_base_sha="b" * 40, event="item_accepted",
                    lane="brain_puzzle", candidate_id="candidate-1")
        a = build_journal_pr_proposal(genesis(), **args)
        b = build_journal_pr_proposal(genesis(), **args)
        self.assertEqual(a["head_branch"], b["head_branch"])
        self.assertEqual(a["proposed_digest"], b["proposed_digest"])

    def test_rejects_invalid_base_sha(self):
        with self.assertRaisesRegex(ValueError, "expected_base_sha_invalid"):
            build_journal_pr_proposal(genesis(), expected_base_sha="bad",
                event="item_accepted", lane="brain_puzzle", candidate_id="x")

    def test_rejects_invalid_fields_type(self):
        with self.assertRaisesRegex(ValueError, "fields_must_be_object"):
            build_journal_pr_proposal(genesis(), expected_base_sha="b" * 40,
                event="item_accepted", lane="brain_puzzle", candidate_id="x", fields=[])

    def test_rejects_invalid_journal_transition(self):
        with self.assertRaises(ValueError):
            build_journal_pr_proposal(genesis(), expected_base_sha="b" * 40,
                event="upload_attempt_consumed", lane="brain_puzzle", candidate_id="x")


if __name__ == "__main__":
    unittest.main()
