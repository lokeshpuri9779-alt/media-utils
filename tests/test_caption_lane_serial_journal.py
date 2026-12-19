import unittest

from astra_v2.caption_lane_batch_state import LANES
from astra_v2.caption_lane_serial_journal import (
    GENESIS, SCHEMA, append_journal_event, validate_serial_journal,
)


def empty():
    return {"schema": SCHEMA, "initial_state_commit": "a" * 40, "events": []}


def add(journal, event, lane=LANES[0], candidate="c0", **fields):
    return append_journal_event(journal, event=event, lane=lane, candidate_id=candidate, **fields)


class CaptionLaneSerialJournalTests(unittest.TestCase):
    def test_hash_chained_single_item_full_success(self):
        j = add(empty(), "item_accepted")
        j = add(j, "upload_attempt_consumed")
        j = add(j, "public_processed_confirmed", video_id="abcdefghijk",
                privacy_status="public", processing_status="processed")
        j = add(j, "state_reconciliation_confirmed",
                state_commit_before="a" * 40, state_commit_after="b" * 40)
        result = validate_serial_journal(j)
        self.assertEqual(result["completed_lanes"], [LANES[0]])
        self.assertEqual(result["initial_state_commit"], "a" * 40)
        self.assertEqual(result["current_state_commit"], "b" * 40)
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])

    def test_indeterminate_upload_is_terminal_and_cannot_retry(self):
        j = add(empty(), "item_accepted")
        j = add(j, "upload_attempt_consumed")
        j = add(j, "upload_result_indeterminate")
        with self.assertRaisesRegex(ValueError, "terminal_item_mutation"):
            add(j, "upload_attempt_consumed")

    def test_duplicate_attempt_is_rejected(self):
        j = add(empty(), "item_accepted")
        j = add(j, "upload_attempt_consumed")
        with self.assertRaisesRegex(ValueError, "upload_retry_forbidden"):
            add(j, "upload_attempt_consumed")

    def test_cannot_reconcile_before_public_processed_readback(self):
        j = add(empty(), "item_accepted")
        j = add(j, "upload_attempt_consumed")
        with self.assertRaisesRegex(ValueError, "reconciliation_invalid"):
            add(j, "state_reconciliation_confirmed",
                state_commit_before="a" * 40, state_commit_after="b" * 40)

    def test_rejects_hash_chain_tampering(self):
        j = add(empty(), "item_accepted")
        j["events"][0]["lane"] = LANES[1]
        with self.assertRaisesRegex(ValueError, "event_hash_invalid"):
            validate_serial_journal(j)

    def test_stopped_item_blocks_entire_batch(self):
        j = add(empty(), "item_accepted")
        j = add(j, "item_stopped")
        with self.assertRaisesRegex(ValueError, "acceptance_invalid"):
            add(j, "item_accepted", candidate="replacement")

    def test_rejects_second_active_item_before_reconciliation(self):
        j = add(empty(), "item_accepted")
        with self.assertRaisesRegex(ValueError, "acceptance_invalid"):
            add(j, "item_accepted", candidate="c1")

    def test_rejects_duplicate_video_id(self):
        j = add(empty(), "item_accepted")
        j = add(j, "upload_attempt_consumed")
        j = add(j, "public_processed_confirmed", video_id="abcdefghijk",
                privacy_status="public", processing_status="processed")
        j = add(j, "state_reconciliation_confirmed",
                state_commit_before="a" * 40, state_commit_after="b" * 40)
        j = add(j, "item_accepted", lane=LANES[1], candidate="c1")
        j = add(j, "upload_attempt_consumed", lane=LANES[1], candidate="c1")
        with self.assertRaisesRegex(ValueError, "public_confirmation_invalid"):
            add(j, "public_processed_confirmed", lane=LANES[1], candidate="c1",
                video_id="abcdefghijk", privacy_status="public", processing_status="processed")

    def test_rejects_broken_state_commit_chain(self):
        j = add(empty(), "item_accepted")
        j = add(j, "upload_attempt_consumed")
        j = add(j, "public_processed_confirmed", video_id="abcdefghijk",
                privacy_status="public", processing_status="processed")
        j = add(j, "state_reconciliation_confirmed",
                state_commit_before="a" * 40, state_commit_after="b" * 40)
        j = add(j, "item_accepted", lane=LANES[1], candidate="c1")
        j = add(j, "upload_attempt_consumed", lane=LANES[1], candidate="c1")
        j = add(j, "public_processed_confirmed", lane=LANES[1], candidate="c1",
                video_id="12345678901", privacy_status="public", processing_status="processed")
        with self.assertRaisesRegex(ValueError, "state_commit_chain_broken"):
            add(j, "state_reconciliation_confirmed", lane=LANES[1], candidate="c1",
                state_commit_before="c" * 40, state_commit_after="d" * 40)


    def test_rejects_missing_or_malformed_initial_state_anchor(self):
        j = empty()
        j.pop("initial_state_commit")
        with self.assertRaisesRegex(ValueError, "initial_state_commit_invalid"):
            validate_serial_journal(j)
        j = empty()
        j["initial_state_commit"] = "not-a-commit"
        with self.assertRaisesRegex(ValueError, "initial_state_commit_invalid"):
            validate_serial_journal(j)

    def test_first_reconciliation_must_start_at_initial_state_anchor(self):
        j = add(empty(), "item_accepted")
        j = add(j, "upload_attempt_consumed")
        j = add(j, "public_processed_confirmed", video_id="abcdefghijk",
                privacy_status="public", processing_status="processed")
        with self.assertRaisesRegex(ValueError, "state_commit_chain_broken"):
            add(j, "state_reconciliation_confirmed",
                state_commit_before="c" * 40, state_commit_after="b" * 40)

    def test_rejects_reserved_field_override(self):
        with self.assertRaisesRegex(ValueError, "reserved_field_override"):
            add(empty(), "item_accepted", sequence=9)

    def test_rejects_wrong_lane_order(self):
        with self.assertRaisesRegex(ValueError, "acceptance_invalid"):
            add(empty(), "item_accepted", lane=LANES[1])

    def test_rejects_event_sequence_or_previous_hash_tampering(self):
        j = add(empty(), "item_accepted")
        j["events"][0]["sequence"] = 4
        with self.assertRaisesRegex(ValueError, "sequence_invalid"):
            validate_serial_journal(j)

    def test_next_lane_only_after_prior_reconciliation(self):
        j = add(empty(), "item_accepted")
        j = add(j, "upload_attempt_consumed")
        j = add(j, "public_processed_confirmed", video_id="abcdefghijk",
                privacy_status="public", processing_status="processed")
        j = add(j, "state_reconciliation_confirmed",
                state_commit_before="a" * 40, state_commit_after="b" * 40)
        j = add(j, "item_accepted", lane=LANES[1], candidate="c1")
        self.assertEqual(validate_serial_journal(j)["completed_lanes"], [LANES[0]])


if __name__ == "__main__":
    unittest.main()
