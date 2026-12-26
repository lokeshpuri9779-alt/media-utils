import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from astra_v2.caption_lane_durable_queue import admit_caption_candidate


class CaptionLaneDurableQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        self.state_path = self.root / "astra_v2_state.json"
        self.duplicate_path = self.root / "astra_duplicate_protection.json"
        self.queue_path = self.root / "astra_caption_queue.json"
        self.preflight_path = self.bundle / "caption-lane-fresh-preflight.json"
        self.authorization_path = self.bundle / "caption-lane-release-authorization.json"
        self.commit = "a" * 40
        (self.bundle / "candidate.json").write_text('{"content_id":"candidate-01"}')
        (self.bundle / "rayvan-short.mp4").write_bytes(b"video-bytes")
        (self.bundle / "rayvan-short.captions.json").write_text('[{"text":"caption"}]')
        self.authorization_path.write_text('{"signed":"authorization"}')
        self.state_path.write_text(json.dumps({"version": 2, "published": {}}))
        self.duplicate_path.write_text(json.dumps({"schema_version": 1, "published": {}}))
        self.now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)\n        state_bytes = self.state_path.read_bytes()
        fetched_at = self.now.isoformat()
        admission = {
            "schema": "astra.caption.admission_preflight.v1",
            "content_id": "candidate-01", "admission_preflight": "pass",
            "duplicate_history_checked": True,
            "quota_and_spacing_preflight_checked": True,
            "live_quota_checked": False,
            "final_duplicate_check_required": True,
            "fresh_live_preflight_required": True,
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "queue_written": False, "published": False,
        }
        preflight = {
            "schema": "astra.caption.lane_fresh_preflight.v1",
            "candidate_id": "candidate-01", "authorization_verified": True,
            "snapshot": {
                "source_branch": "astra-state", "source_commit": self.commit,
                "fetched_at": fetched_at, "age_seconds": 0,
                "sha256": hashlib.sha256(state_bytes).hexdigest(),
            },
            "admission": admission,
            "fresh_duplicate_history_checked": True,
            "fresh_internal_daily_quota_and_spacing_checked": True,
            "external_platform_quota_checked": False,
            "external_platform_duplicate_check_required": True,
            "publisher_eligibility_granted": False, "queue_written": False, "published": False,
        }
        self.preflight_path.write_text(json.dumps(preflight))
        hashes = {
            "candidate_sha256": self.digest(self.bundle / "candidate.json"),
            "video_sha256": self.digest(self.bundle / "rayvan-short.mp4"),
            "captions_sha256": self.digest(self.bundle / "rayvan-short.captions.json"),
        }
        preview = {
            "schema": "astra.caption.lane_queue_write_preview.v1",
            "candidate_id": "candidate-01",
            "channel_id": "UC" + "a" * 22,
            "queue_record": {
                "content_id": "candidate-01", "genre": "nonfiction",
                "format": "short", "renderer": "caption_only",
            },
            "evidence": hashes,
            "requires_separate_live_queue_activation": True,
            "production_approved": False, "production_ready": False,
            "publisher_eligible": False, "queue_written": False, "published": False,
        }
        (self.bundle / "caption-lane-queue-write-preview.json").write_text(json.dumps(preview))
        self.verified = {
            "status": "caption_lane_queue_integration_authorization_verified",
            "candidate_id": "candidate-01", "queue_integration_authorized": True,
            "publisher_eligible": False, "queue_written": False, "published": False,
            "authorized_by": "independent-release-reviewer",
            "expires_at": "2026-12-27T00:00:00+00:00",
        }
        self.now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)

    @staticmethod
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def admit(self, **overrides):
        args = {
            "bundle_dir": self.bundle, "queue_path": self.queue_path,
            "verified_release_authorization": self.verified,
            "release_authorization_path": self.authorization_path,
            "current_state_commit": self.commit,
            "fresh_preflight_path": self.preflight_path,
            "state_path": self.state_path,
            "duplicate_protection_path": self.duplicate_path,
            "now": self.now,
        }
        args.update(overrides)
        return admit_caption_candidate(**args)

    def test_admits_pending_review_without_publisher_or_upload_authority(self):
        result = self.admit()
        self.assertEqual(result["status"], "caption_candidate_admitted_pending_release_review")
        self.assertFalse(result["publisher_eligible"])
        self.assertFalse(result["published"])
        self.assertFalse(result["upload_attempt_consumed"])
        queue = json.loads(self.queue_path.read_text())
        self.assertEqual(queue["entries"]["candidate-01"]["status"], "pending_release_review")

    def test_identical_retry_is_idempotent(self):
        self.admit()
        result = self.admit()
        self.assertEqual(result["status"], "already_admitted")

    def test_stale_state_snapshot_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "state_snapshot_stale"):
            self.admit(current_state_commit="b" * 40)

    def test_blocked_admission_preflight_is_rejected(self):
        report = json.loads(self.preflight_path.read_text())
        report["admission"]["admission_preflight"] = "blocked"
        report["admission"]["reason"] = "pending_upload_processing"
        self.preflight_path.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "fresh_admission_preflight_not_clear"):
            self.admit()

    def test_incomplete_duplicate_and_quota_checks_are_rejected(self):
        report = json.loads(self.preflight_path.read_text())
        report["admission"]["duplicate_history_checked"] = False
        self.preflight_path.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "fresh_admission_preflight_not_clear"):
            self.admit()

    def test_pending_upload_in_fresh_state_is_rejected(self):
        state = {"version": 2, "published": {}, "pending": {"other-candidate": {}}}
        self.state_path.write_text(json.dumps(state))
        report = json.loads(self.preflight_path.read_text())
        report["snapshot"]["sha256"] = self.digest(self.state_path)
        report["admission"]["admission_preflight"] = "blocked"
        report["admission"]["reason"] = "pending_upload_processing"
        self.preflight_path.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "fresh_admission_preflight_not_clear"):
            self.admit()

    def test_snapshot_state_digest_mismatch_is_rejected(self):
        report = json.loads(self.preflight_path.read_text())
        report["snapshot"]["sha256"] = "0" * 64
        self.preflight_path.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "state_snapshot_digest_mismatch"):
            self.admit()

    def test_published_candidate_is_rejected(self):
        self.state_path.write_text(json.dumps({
            "version": 2, "published": {"candidate-01": {"video_id": "existing"}}
        }))
        with self.assertRaisesRegex(ValueError, "already_published"):
            self.admit()

    def test_media_digest_mismatch_is_rejected(self):
        (self.bundle / "rayvan-short.mp4").write_bytes(b"changed-video")
        with self.assertRaisesRegex(ValueError, "media_evidence_digest_mismatch"):
            self.admit()

    def test_unverified_authorization_is_rejected(self):
        bad = dict(self.verified, publisher_eligible=True)
        with self.assertRaisesRegex(ValueError, "signed_integration_authorization_required"):
            self.admit(verified_release_authorization=bad)

    def test_expired_authorization_is_rejected(self):
        bad = dict(self.verified, expires_at="2026-12-26T11:59:00+00:00")
        with self.assertRaisesRegex(ValueError, "authorization_expired"):
            self.admit(verified_release_authorization=bad)


if __name__ == "__main__":
    unittest.main()
