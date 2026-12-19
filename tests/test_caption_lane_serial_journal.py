import unittest

from astra_v2.caption_lane_batch_state import LANES
from astra_v2.caption_lane_serial_journal import (
    GENESIS, SCHEMA, append_journal_event, validate_serial_journal,
)


def empty():
    return {"schema": SCHEMA, "events": []}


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
