import unittest

from astra_v2.caption_lane_batch_state import LANES
from astra_v2.caption_lane_serial_gate import validate_next_serial_item

COMMIT_A = "a" * 40
COMMIT_B = "b" * 40


def next_item(lane=LANES[0], candidate="candidate-0", commit=COMMIT_A):
    return {
        "lane": lane,
        "candidate_id": candidate,
        "fresh_preflight": {
            "schema": "astra.caption.lane_fresh_preflight.v1",
            "candidate_id": candidate,
            "snapshot": {"source_branch": "astra-state", "source_commit": commit},
        },
    }


def completed_first(before=COMMIT_A, after=COMMIT_B):
    return [{
        "lane": LANES[0],
        "upload_status": "public_upload_confirmed",
        "privacy_status": "public",
        "processing_status": "processed",
        "state_reconciled": True,
        "state_commit_before": before,
        "state_commit_after": after,
        "candidate_id": "candidate-0",
        "video_id": "abcdefghijk",
    }]


class CaptionLaneSerialGateTests(unittest.TestCase):
    def test_accepts_first_item_only_with_current_signed_preflight_metadata(self):
        result = validate_next_serial_item(
            completed=[], next_item=next_item(), current_state_commit=COMMIT_A, initial_state_commit=COMMIT_A)
        self.assertEqual(result["decision"], "next_item_protocol_valid")
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])

    def test_requires_next_preflight_to_follow_reconciled_state(self):
        result = validate_next_serial_item(
            completed=completed_first(), next_item=next_item(LANES[1], "candidate-1", COMMIT_B),
            current_state_commit=COMMIT_B, initial_state_commit=COMMIT_A)
        self.assertEqual(result["lane"], LANES[1])
        with self.assertRaisesRegex(ValueError, "stale_after_reconciliation"):
            validate_next_serial_item(
                completed=completed_first(), next_item=next_item(LANES[1], "candidate-1", COMMIT_A),
                current_state_commit=COMMIT_B, initial_state_commit=COMMIT_A)

    def test_stops_if_previous_upload_is_not_confirmed_or_reconciled(self):
        for changes, error in (
            ({"upload_status": "upload_status_check_indeterminate"}, "not_confirmed"),
            ({"state_reconciled": False}, "not_reconciled"),
            ({"processing_status": "uploaded"}, "readback_incomplete"),
        ):
            record = completed_first()[0]
            record.update(changes)
            with self.assertRaisesRegex(ValueError, error):
                validate_next_serial_item(
                    completed=[record], next_item=next_item(LANES[1], "candidate-1", COMMIT_B),
                    current_state_commit=COMMIT_B, initial_state_commit=COMMIT_A)

    def test_requires_strict_lane_order_and_state_commit_chain(self):
        record = completed_first()[0]
        record["lane"] = LANES[1]
        with self.assertRaisesRegex(ValueError, "lane_order"):
            validate_next_serial_item(
                completed=[record], next_item=next_item(LANES[1], "candidate-1", COMMIT_B),
                current_state_commit=COMMIT_B, initial_state_commit=COMMIT_A)
        record = completed_first()[0]
        record["state_commit_before"] = "c" * 40
        with self.assertRaisesRegex(ValueError, "state_commit_chain_broken"):
            validate_next_serial_item(
                completed=[record], next_item=next_item(LANES[1], "candidate-1", COMMIT_B),
                current_state_commit=COMMIT_B, initial_state_commit=COMMIT_A)

    def test_rejects_duplicate_candidate_or_video_identity(self):
        records = completed_first()
        records[0]["candidate_id"] = "candidate-1"
        with self.assertRaisesRegex(ValueError, "candidate_duplicate"):
            validate_next_serial_item(
                completed=records, next_item=next_item(LANES[1], "candidate-1", COMMIT_B),
                current_state_commit=COMMIT_B, initial_state_commit=COMMIT_A)

    def test_rejects_missing_preflight_or_candidate_mismatch(self):
        item = next_item()
        item["fresh_preflight"]["candidate_id"] = "other"
        with self.assertRaisesRegex(ValueError, "preflight_candidate_mismatch"):
            validate_next_serial_item(completed=[], next_item=item, current_state_commit=COMMIT_A, initial_state_commit=COMMIT_A)

    def test_rejects_out_of_order_next_lane(self):
        with self.assertRaisesRegex(ValueError, "next_lane_order"):
            validate_next_serial_item(
                completed=[], next_item=next_item(LANES[1]), current_state_commit=COMMIT_A, initial_state_commit=COMMIT_A)


if __name__ == "__main__":
    unittest.main()
