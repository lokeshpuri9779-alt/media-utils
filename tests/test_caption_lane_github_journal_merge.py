import unittest
from astra_v2.caption_lane_serial_journal import SCHEMA, append_journal_event
from astra_v2.caption_lane_serial_handoff import canonical_journal_digest
from astra_v2.caption_lane_github_journal_merge import verify_merged_journal_pr


def journal():
    base = {"schema": SCHEMA, "initial_state_commit": "a" * 40, "events": []}
    return append_journal_event(base, event="item_accepted",
        lane="brain_puzzle", candidate_id="candidate-1")


def pr():
    return {"state": "closed", "merged": True, "base": "astra-caption-journal",
        "head": "astra-journal-proposal/123456789abc-1234567890abcdef",
        "head_sha": "b" * 40, "merge_commit_sha": "c" * 40}


class JournalPRMergeTests(unittest.TestCase):
    def test_accepts_exact_merged_readback(self):
        j = journal()
        result = verify_merged_journal_pr(pr(), j, expected_head_sha="b" * 40,
            expected_proposed_digest=canonical_journal_digest(j),
            observed_base_ref_sha="d" * 40)
        self.assertTrue(result["merge_confirmed"])
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])

    def test_rejects_unmerged_pr(self):
        snapshot = pr()
        snapshot["merged"] = False
        with self.assertRaisesRegex(ValueError, "not_merged"):
            verify_merged_journal_pr(snapshot, journal(), expected_head_sha="b" * 40,
                expected_proposed_digest=canonical_journal_digest(journal()),
                observed_base_ref_sha="d" * 40)

    def test_rejects_wrong_head_commit(self):
        with self.assertRaisesRegex(ValueError, "head_sha_mismatch"):
            verify_merged_journal_pr(pr(), journal(), expected_head_sha="e" * 40,
                expected_proposed_digest=canonical_journal_digest(journal()),
                observed_base_ref_sha="d" * 40)

    def test_rejects_post_merge_digest_mismatch(self):
        with self.assertRaisesRegex(ValueError, "digest_mismatch"):
            verify_merged_journal_pr(pr(), journal(), expected_head_sha="b" * 40,
                expected_proposed_digest="f" * 64, observed_base_ref_sha="d" * 40)

    def test_rejects_wrong_base_branch(self):
        snapshot = pr()
        snapshot["base"] = "main"
        with self.assertRaisesRegex(ValueError, "base_branch_invalid"):
            verify_merged_journal_pr(snapshot, journal(), expected_head_sha="b" * 40,
                expected_proposed_digest=canonical_journal_digest(journal()),
                observed_base_ref_sha="d" * 40)

if __name__ == "__main__":
    unittest.main()
