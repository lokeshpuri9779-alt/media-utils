import json
import tempfile
import unittest
from pathlib import Path

from astra_v2.control import read_json, read_state_strict, write_json


class ReadStateStrictTests(unittest.TestCase):
    def test_missing_file_is_fresh_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(read_state_strict(Path(tmp) / "state.json"), {})

    def test_valid_v2_state_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            write_json(path, {"version": 2, "attempts": 3, "pending": {}})
            self.assertEqual(read_state_strict(path)["attempts"], 3)
            self.assertFalse(path.with_suffix(".json.tmp").exists())

    def test_corrupt_state_fails_closed_instead_of_resetting(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                read_state_strict(path)
            # Lenient reader keeps its documented fallback behaviour for
            # non-publish callers such as health reporting.
            self.assertEqual(read_json(path), {})

    def test_wrong_version_and_non_object_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.write_text(json.dumps({"version": 1, "attempts": 9}),
                            encoding="utf-8")
            with self.assertRaises(RuntimeError):
                read_state_strict(path)
            path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                read_state_strict(path)


if __name__ == "__main__":
    unittest.main()
