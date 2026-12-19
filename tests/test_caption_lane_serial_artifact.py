import hashlib
import io
import json
import unittest
import zipfile

from astra_v2.caption_lane_serial_artifact import validate_artifact_zip
from astra_v2.caption_lane_serial_journal import SCHEMA


def make_zip(entries=None):
    journal = {"schema": SCHEMA, "initial_state_commit": "a" * 40, "events": []}
    payload = {"serial-journal.json": json.dumps(journal).encode()}
    if entries is not None:
        payload = entries
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in payload.items():
            zf.writestr(name, data)
    return stream.getvalue()


class CaptionLaneSerialArtifactTests(unittest.TestCase):
    def test_valid_archive_digest_and_journal(self):
        archive = make_zip()
        digest = "sha256:" + hashlib.sha256(archive).hexdigest()
        result = validate_artifact_zip(archive, expected_digest=digest)
        self.assertEqual(result["journal_event_count"], 0)
        self.assertEqual(result["journal_path"], "serial-journal.json")

    def test_rejects_wrong_archive_digest(self):
        with self.assertRaisesRegex(ValueError, "digest_mismatch"):
            validate_artifact_zip(make_zip(), expected_digest="sha256:" + "0" * 64)

    def test_rejects_missing_or_ambiguous_journal(self):
        for entries in ({"other.json": b"{}"},
                        {"a/serial-journal.json": b'{"x":1}', "b/journal.json": b'{"x":1}'}):
            archive = make_zip(entries)
            digest = "sha256:" + hashlib.sha256(archive).hexdigest()
            with self.assertRaises(ValueError):
                validate_artifact_zip(archive, expected_digest=digest)

    def test_rejects_traversal_and_backslash_paths(self):
        for name in ("../serial-journal.json", "folder" + chr(92) + "serial-journal.json", "folder" + chr(92) * 2 + "serial-journal.json"):
            archive = make_zip({name: b"{}"})
            digest = "sha256:" + hashlib.sha256(archive).hexdigest()
            with self.assertRaises(ValueError):
                validate_artifact_zip(archive, expected_digest=digest)

    def test_rejects_malformed_journal(self):
        archive = make_zip({"serial-journal.json": b'{"schema":"bad"}'})
        digest = "sha256:" + hashlib.sha256(archive).hexdigest()
        with self.assertRaises(ValueError):
            validate_artifact_zip(archive, expected_digest=digest)


if __name__ == "__main__":
    unittest.main()
