import unittest
from astra_v2.caption_lane_serial_journal import SCHEMA, append_journal_event
from astra_v2.caption_lane_github_journal_pr_validate import validate_journal_pr_change


def genesis():
    return {"schema": SCHEMA, "initial_state_commit": "a" * 40, "events": []}


def proposal(base=None):
    return append_journal_event(base or genesis(), event="item_accepted",
        lane="brain_puzzle", candidate_id="candidate-1")


class JournalPRValidationTests(unittest.TestCase):
    def test_accepts_exactly_one_valid_append(self):
        base = genesis()
        proposed = proposal(base)
        result = validate_journal_pr_change(base, proposed,
            expected_base_sha="b" * 40, actual_base_sha="b" * 40,
            head_ref="astra-journal-proposal/123456789abc-1234567890abcdef",
            changed_paths=["serial-journal.json"])
        self.assertEqual(result["event_count_after"], 1)
        self.assertEqual(result["appended_event"]["event"], "item_accepted")
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])

    def test_rejects_stale_base(self):
        with self.assertRaisesRegex(ValueError, "base_commit_mismatch"):
            validate_journal_pr_change(genesis(), proposal(),
                expected_base_sha="b" * 40, actual_base_sha="c" * 40,
                head_ref="astra-journal-proposal/123456789abc-1234567890abcdef",
                changed_paths=["serial-journal.json"])

    def test_rejects_extra_changed_file(self):
        with self.assertRaisesRegex(ValueError, "changed_paths_invalid"):
            validate_journal_pr_change(genesis(), proposal(),
                expected_base_sha="b" * 40, actual_base_sha="b" * 40,
                head_ref="astra-journal-proposal/123456789abc-1234567890abcdef",
                changed_paths=["README.md", "serial-journal.json"])

    def test_rejects_rewritten_history(self):
        base = proposal()
        altered = dict(base)
        altered["events"] = [dict(base["events"][0], candidate_id="forged")]
        with self.assertRaises(ValueError):
            validate_journal_pr_change(base, altered,
                expected_base_sha="b" * 40, actual_base_sha="b" * 40,
                head_ref="astra-journal-proposal/123456789abc-1234567890abcdef",
                changed_paths=["serial-journal.json"])

    def test_rejects_more_than_one_event(self):
        base = genesis()
        one = proposal(base)
        two = append_journal_event(one, event="upload_attempt_consumed",
            lane="brain_puzzle", candidate_id="candidate-1")
        with self.assertRaisesRegex(ValueError, "exactly_one_event"):
            validate_journal_pr_change(base, two,
                expected_base_sha="b" * 40, actual_base_sha="b" * 40,
                head_ref="astra-journal-proposal/123456789abc-1234567890abcdef",
                changed_paths=["serial-journal.json"])

if __name__ == "__main__":
    unittest.main()
