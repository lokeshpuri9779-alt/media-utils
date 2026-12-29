import tempfile
import unittest
from pathlib import Path

from astra_v2.run import (
    archive_reserved_story_identity,
    restore_story_fingerprint_ledger,
)
from astra_v2.story_ledger import StoryLedgerError, read_ledger


FP_A = "a" * 64
FP_B = "b" * 64


class PublisherStoryFingerprintLedgerTests(unittest.TestCase):
    def test_restore_migrates_known_identities_and_reports_legacy_gaps(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "astra_story_fingerprints.json"
            state = {
                "reserved": {"new": {"plot_fingerprint": FP_A}},
                "pending": {"video-1": {"plot_fingerprint": FP_B}},
                "published": {"legacy": {"content_id": "legacy-no-hash"}},
            }
            result = restore_story_fingerprint_ledger(state, path)
            self.assertTrue(result["verified"])
            self.assertFalse(result["complete"])
            self.assertEqual(result["coverage"]["missing"], 1)
            self.assertEqual(set(read_ledger(path)["archived"]), {FP_A, FP_B})

    def test_reserved_identity_is_archived_before_transfer(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "astra_story_fingerprints.json"
            result = archive_reserved_story_identity(
                path, {"plot_fingerprint": FP_A, "content_id": "candidate-1"}
            )
            self.assertTrue(result["archived"])
            self.assertEqual(read_ledger(path)["archived"], [FP_A])

    def test_missing_legacy_fingerprint_keeps_existing_guards_without_fake_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "astra_story_fingerprints.json"
            result = archive_reserved_story_identity(path, {"content_id": "legacy"})
            self.assertFalse(result["archived"])
            self.assertEqual(result["reason"], "missing_fingerprint")
            self.assertFalse(path.exists())

    def test_corrupt_restored_archive_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "astra_story_fingerprints.json"
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaisesRegex(StoryLedgerError, "unreadable"):
                restore_story_fingerprint_ledger(
                    {"published": {"old": {"plot_fingerprint": FP_A}}}, path
                )
            self.assertEqual(path.read_text(encoding="utf-8"), "{broken")


if __name__ == "__main__":
    unittest.main()
