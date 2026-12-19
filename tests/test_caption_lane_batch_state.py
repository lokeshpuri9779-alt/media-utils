import unittest

from astra_v2.caption_lane_batch_state import LANES, validate_shared_state_snapshot


CURRENT = "a" * 40


def reports(commit=CURRENT):
    return {lane: {"snapshot": {"source_commit": commit}} for lane in LANES}


class CaptionLaneBatchStateTests(unittest.TestCase):
    def test_accepts_nine_snapshots_from_current_commit(self):
        result = validate_shared_state_snapshot(reports(), current_state_commit=CURRENT)
        self.assertEqual(result["verified_count"], 9)
        self.assertEqual(result["current_state_commit"], CURRENT)

    def test_rejects_missing_or_extra_lane(self):
        value = reports()
        value.pop(LANES[0])
        with self.assertRaisesRegex(ValueError, "lane_set_invalid"):
            validate_shared_state_snapshot(value, current_state_commit=CURRENT)
        value = reports()
        value["unexpected"] = {"snapshot": {"source_commit": CURRENT}}
        with self.assertRaisesRegex(ValueError, "lane_set_invalid"):
            validate_shared_state_snapshot(value, current_state_commit=CURRENT)

    def test_rejects_stale_snapshot(self):
        value = reports()
        value[LANES[3]] = {"snapshot": {"source_commit": "b" * 40}}
        with self.assertRaisesRegex(ValueError, "stale"):
            validate_shared_state_snapshot(value, current_state_commit=CURRENT)

    def test_rejects_missing_malformed_or_non_sha_commit(self):
        for report in ({}, {"snapshot": {}}, {"snapshot": {"source_commit": "main"}}):
            value = reports()
            value[LANES[0]] = report
            with self.assertRaises(ValueError):
                validate_shared_state_snapshot(value, current_state_commit=CURRENT)

    def test_rejects_invalid_current_commit(self):
        with self.assertRaisesRegex(ValueError, "current_state_commit_invalid"):
            validate_shared_state_snapshot(reports(), current_state_commit="main")


if __name__ == "__main__":
    unittest.main()
