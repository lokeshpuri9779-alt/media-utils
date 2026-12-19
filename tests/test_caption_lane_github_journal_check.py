import unittest
from unittest.mock import patch
from astra_v2 import caption_lane_github_journal_check as check

class ReadbackCheckTests(unittest.TestCase):
    def test_readback_reports_verified_empty_journal_without_writes(self):
        journal = {"schema":"astra.caption.nine_lane_serial_journal.v1",
                   "initial_state_commit":"a"*40,"events":[]}
        class Fake:
            repository="lokeshpuri9779-alt/media-utils"
            def __init__(self): self.reads=0
            def read_ref(self, branch):
                self.reads+=1
                return "b"*40
            def read_journal(self, sha, path): return journal
        fake=Fake()
        with patch.object(check, "GitHubCLIAdapter", return_value=fake):
            result=check.verify()
        self.assertEqual(fake.reads, 2)
        self.assertEqual(result["event_count"], 0)
        self.assertFalse(result["write_performed"])
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])

    def test_readback_fails_if_ref_moves_during_verification(self):
        class Fake:
            repository="lokeshpuri9779-alt/media-utils"
            def __init__(self): self.reads=0
            def read_ref(self, branch):
                self.reads+=1
                return ("b" if self.reads==1 else "c")*40
            def read_journal(self, sha, path):
                return {"schema":"astra.caption.nine_lane_serial_journal.v1",
                        "initial_state_commit":"a"*40,"events":[]}
        with patch.object(check, "GitHubCLIAdapter", return_value=Fake()):
            with self.assertRaisesRegex(RuntimeError, "changed_during_read"):
                check.verify()

if __name__ == "__main__":
    unittest.main()
