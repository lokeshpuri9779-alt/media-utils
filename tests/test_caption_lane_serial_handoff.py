from datetime import datetime, timedelta, timezone

import unittest

from astra_v2.caption_lane_serial_handoff import (
    SCHEMA, canonical_journal_digest, validate_handoff,
    validate_just_in_time_candidate,
)
from astra_v2.caption_lane_serial_journal import SCHEMA as JOURNAL_SCHEMA


def valid_handoff():
    journal = {
        "schema": JOURNAL_SCHEMA,
        "initial_state_commit": "a" * 40,
        "events": [],
    }
    return {
        "schema": SCHEMA,
        "execution_mode": "dry_run",
        "source": {
            "repository": "lokeshpuri9779-alt/media-utils",
            "branch": "main",
            "workflow_path": ".github/workflows/astra-caption-nine-lane-coordinator.yml",
            "run_id": 12345,
            "run_status": "completed",
            "run_conclusion": "success",
            "head_sha": "b" * 40,
            "artifact_id": 67890,
            "artifact_name": "astra-caption-serial-journal-12345",
            "artifact_digest": "c" * 64,
        },
        "journal": journal,
        "journal_digest": canonical_journal_digest(journal),
    }


class CaptionLaneSerialHandoffTests(unittest.TestCase):
    def test_valid_immutable_handoff_is_metadata_only(self):
        result = validate_handoff(valid_handoff())
        self.assertEqual(result["source_run_id"], 12345)
        self.assertEqual(result["journal_event_count"], 0)
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["upload_called"])

    def test_rejects_live_mode(self):
        handoff = valid_handoff()
        handoff["execution_mode"] = "live"
        with self.assertRaisesRegex(ValueError, "live_mode_forbidden"):
            validate_handoff(handoff)

    def test_rejects_wrong_repository_branch_or_workflow(self):
        for field, value in (("repository", "attacker/fork"),
                             ("branch", "feature"),
                             ("workflow_path", ".github/workflows/other.yml")):
            handoff = valid_handoff()
            handoff["source"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_handoff(handoff)

    def test_rejects_untrusted_run_state(self):
        handoff = valid_handoff()
        handoff["source"]["run_conclusion"] = "failure"
        with self.assertRaisesRegex(ValueError, "not_successful"):
            validate_handoff(handoff)

    def test_rejects_artifact_identity_and_digest_mismatch(self):
        handoff = valid_handoff()
        handoff["source"]["artifact_name"] = "other"
        with self.assertRaisesRegex(ValueError, "artifact_name_invalid"):
            validate_handoff(handoff)
        handoff = valid_handoff()
        handoff["source"]["artifact_digest"] = "bad"
        with self.assertRaisesRegex(ValueError, "artifact_digest_invalid"):
            validate_handoff(handoff)

    def test_rejects_modified_journal(self):
        handoff = valid_handoff()
        handoff["journal"]["initial_state_commit"] = "d" * 40
        with self.assertRaisesRegex(ValueError, "digest_mismatch"):
            validate_handoff(handoff)


if __name__ == "__main__":
    unittest.main()
