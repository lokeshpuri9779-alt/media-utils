import json
import tempfile
import unittest
from pathlib import Path
from astra_v2.caption_lane_serial_handoff import canonical_journal_digest
from astra_v2.caption_lane_serial_journal import SCHEMA, validate_serial_journal
from astra_v2.caption_lane_serial_store import append_event_atomic

def empty():
    return {"schema": SCHEMA, "initial_state_commit": "a" * 40, "events": []}

class CaptionLaneSerialStoreTests(unittest.TestCase):
    def test_atomic_append_updates_digest_and_validates_history(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "serial-journal.json"
            journal = empty()
            path.write_text(json.dumps(journal), encoding="utf-8")
            result = append_event_atomic(path, expected_journal_digest=canonical_journal_digest(journal),
                event="item_accepted", lane="brain_puzzle", candidate_id="candidate-1")
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(validate_serial_journal(stored)["event_count"], 1)
            self.assertEqual(result["event_count"], 1)
            self.assertEqual(result["journal_digest"], canonical_journal_digest(stored))
            self.assertFalse(result["publication_authorized"])
            self.assertFalse(result["upload_called"])
            self.assertFalse(path.with_name(path.name + ".lock").exists())

    def test_stale_digest_cannot_overwrite_newer_journal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "serial-journal.json"
            journal = empty()
            path.write_text(json.dumps(journal), encoding="utf-8")
            append_event_atomic(path, expected_journal_digest=canonical_journal_digest(journal),
                event="item_accepted", lane="brain_puzzle", candidate_id="candidate-1")
            before = path.read_bytes()
            with self.assertRaisesRegex(ValueError, "compare_and_swap_conflict"):
                append_event_atomic(path, expected_journal_digest=canonical_journal_digest(journal),
                    event="item_accepted", lane="brain_puzzle", candidate_id="candidate-2")
            self.assertEqual(path.read_bytes(), before)

    def test_existing_lock_blocks_writer_without_modifying_journal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "serial-journal.json"
            journal = empty()
            path.write_text(json.dumps(journal), encoding="utf-8")
            path.with_name(path.name + ".lock").write_text("another writer", encoding="utf-8")
            before = path.read_bytes()
            with self.assertRaisesRegex(ValueError, "lock_already_exists"):
                append_event_atomic(path, expected_journal_digest=canonical_journal_digest(journal),
                    event="item_accepted", lane="brain_puzzle", candidate_id="candidate-1")
            self.assertEqual(path.read_bytes(), before)

    def test_symlink_journal_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real = root / "real.json"
            real.write_text(json.dumps(empty()), encoding="utf-8")
            link = root / "link.json"
            link.symlink_to(real)
            with self.assertRaisesRegex(ValueError, "symlink_forbidden|missing_or_invalid"):
                append_event_atomic(link, expected_journal_digest=canonical_journal_digest(empty()),
                    event="item_accepted", lane="brain_puzzle", candidate_id="candidate-1")

    def test_invalid_transition_leaves_journal_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "serial-journal.json"
            journal = empty()
            path.write_text(json.dumps(journal), encoding="utf-8")
            before = path.read_bytes()
            with self.assertRaisesRegex(ValueError, "unknown_item"):
                append_event_atomic(path, expected_journal_digest=canonical_journal_digest(journal),
                    event="upload_attempt_consumed", lane="brain_puzzle", candidate_id="missing")
            self.assertEqual(path.read_bytes(), before)

if __name__ == "__main__":
    unittest.main()
