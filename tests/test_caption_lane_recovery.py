"""Tests for strict, upload-free caption lane recovery evidence validation."""
import json
import hashlib
import tempfile
import unittest
from pathlib import Path

from astra_v2.caption_lane_recovery import (read_recovery_evidence, validate_recovery_evidence, validate_preflight_binding, validate_fresh_snapshot_binding)


class CaptionLaneRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.attempt = {
            "schema": "astra.caption.lane_upload_attempt.v1",
            "status": "attempt_consumed_before_upload_call",
            "automatic_retry": False,
            "attempt_id": "attempt-1",
            "candidate_id": "candidate-1",
            "channel_id": "UC" + "a" * 22,
            "video_sha256": "a" * 64,
        }
        self.result = {
            "schema": "astra.caption.lane_upload_result.v1",
            "status": "public_upload_confirmed",
            "published": True,
            "privacy_status": "public",
            "upload_status": "processed",
            "automatic_retry": False,
            "attempt_id": "attempt-1",
            "candidate_id": "candidate-1",
            "channel_id": "UC" + "a" * 22,
            "video_id": "AbCdEf123_-",
            "url": "https://www.youtube.com/watch?v=AbCdEf123_-",
        }

    def test_accepts_matching_confirmed_public_processed_evidence(self):
        validated = validate_recovery_evidence(self.attempt, self.result)
        self.assertEqual(validated["video_id"], self.result["video_id"])
        self.assertEqual(validated["video_sha256"], "a" * 64)

    def test_rejects_attempt_result_identity_mismatch(self):
        for field in ("attempt_id", "candidate_id", "channel_id"):
            with self.subTest(field=field):
                result = dict(self.result, **{field: "different"})
                with self.assertRaisesRegex(ValueError, "identity_mismatch"):
                    validate_recovery_evidence(self.attempt, result)

    def test_rejects_unconsumed_attempt_and_retry_enabled(self):
        for changes in ({"status": "not_consumed"}, {"automatic_retry": True}):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    validate_recovery_evidence(dict(self.attempt, **changes), self.result)

    def test_rejects_private_or_unprocessed_result(self):
        for changes in ({"privacy_status": "private"}, {"upload_status": "uploaded"}):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, "not_confirmed_public_and_processed"):
                    validate_recovery_evidence(self.attempt, dict(self.result, **changes))

    def test_rejects_result_retry_enabled_or_not_published(self):
        for changes in ({"automatic_retry": True}, {"published": False}):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    validate_recovery_evidence(self.attempt, dict(self.result, **changes))

    def test_rejects_malformed_digest_video_id_and_url(self):
        cases = (
            (dict(self.attempt, video_sha256="z" * 64), self.result),
            (self.attempt, dict(self.result, video_id="../bad")),
            (self.attempt, dict(self.result, url="https://example.com/not-the-video")),
        )
        for attempt, result in cases:
            with self.subTest(attempt=attempt, result=result):
                with self.assertRaises(ValueError):
                    validate_recovery_evidence(attempt, result)

    def test_rejects_wrong_schema_and_missing_identity(self):
        with self.assertRaisesRegex(ValueError, "attempt_schema_invalid"):
            validate_recovery_evidence(dict(self.attempt, schema="wrong"), self.result)
        with self.assertRaises(ValueError):
            validate_recovery_evidence(self.attempt, dict(self.result, channel_id=""))

    def test_reads_bounded_regular_evidence_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            attempt_path, result_path = root / "attempt.json", root / "result.json"
            attempt_path.write_text(json.dumps(self.attempt))
            result_path.write_text(json.dumps(self.result))
            self.assertEqual(read_recovery_evidence(attempt_path, result_path)["video_id"], "AbCdEf123_-")
            result_path.write_text("x" * (1024 * 1024 + 1))
            with self.assertRaisesRegex(ValueError, "missing_or_invalid"):
                read_recovery_evidence(attempt_path, result_path)


    def test_rejects_missing_and_malformed_evidence_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            attempt_path = root / "attempt.json"
            result_path = root / "result.json"
            attempt_path.write_text(json.dumps(self.attempt))
            with self.assertRaisesRegex(ValueError, "missing_or_invalid"):
                read_recovery_evidence(attempt_path, result_path)
            result_path.write_text("{not-json")
            with self.assertRaisesRegex(ValueError, "unreadable"):
                read_recovery_evidence(attempt_path, result_path)

    def test_rejects_non_object_json_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            attempt_path, result_path = root / "attempt.json", root / "result.json"
            attempt_path.write_text("[]")
            result_path.write_text(json.dumps(self.result))
            with self.assertRaisesRegex(ValueError, "must_be_objects"):
                read_recovery_evidence(attempt_path, result_path)

    def test_rejects_symlinked_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real = root / "real.json"
            real.write_text(json.dumps(self.attempt))
            link = root / "attempt.json"
            link.symlink_to(real)
            result = root / "result.json"
            result.write_text(json.dumps(self.result))
            with self.assertRaisesRegex(ValueError, "missing_or_invalid"):
                read_recovery_evidence(link, result)


    def test_binds_recovery_to_signed_preflight_identity_and_actual_media(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            files = {
                'candidate.json': b'{"candidate":"x"}',
                'rayvan-short.mp4': b'verified-video-bytes',
                'rayvan-short.captions.json': b'{"captions":[]}',
            }
            for name, payload in files.items():
                (root / name).write_bytes(payload)
            digests = {
                field: hashlib.sha256((root / name).read_bytes()).hexdigest()
                for field, name in (
                    ('candidate_sha256', 'candidate.json'),
                    ('video_sha256', 'rayvan-short.mp4'),
                    ('captions_sha256', 'rayvan-short.captions.json'),
                )
            }
            platform = {'candidate_id': self.attempt['candidate_id'], 'channel_id': self.attempt['channel_id'], **digests}
            attempt = dict(self.attempt, video_sha256=digests["video_sha256"])
            result = dict(self.result, video_sha256=digests["video_sha256"])
            identity = validate_recovery_evidence(attempt, result)
            self.assertTrue(validate_preflight_binding(identity, platform, root))
            with self.assertRaisesRegex(ValueError, 'video_digest_mismatch'):
                validate_preflight_binding(identity, dict(platform, video_sha256='b' * 64), root)
            with self.assertRaisesRegex(ValueError, 'candidate_mismatch'):
                validate_preflight_binding(identity, dict(platform, candidate_id='other'), root)

    def test_rejects_missing_preflight_media(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            identity = validate_recovery_evidence(self.attempt, self.result)
            platform = {'candidate_id': identity['candidate_id'], 'channel_id': identity['channel_id'],
                        'video_sha256': identity['video_sha256'], 'candidate_sha256': 'a' * 64,
                        'captions_sha256': 'b' * 64}
            with self.assertRaisesRegex(ValueError, 'media_missing'):
                validate_preflight_binding(identity, platform, root)

    def test_validates_retained_fresh_snapshot_identity_and_state_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "fresh.json"
            projection = {"schema": "astra.caption.publisher_candidate_projection.v1", "candidate_id": self.attempt["candidate_id"], "candidate_sha256": "1" * 64, "video_sha256": "a" * 64, "captions_sha256": "2" * 64}
            projection_raw = json.dumps(projection).encode("utf-8")
            (Path(directory) / "publisher-candidate-projection.json").write_bytes(projection_raw)
            report = {
                "schema": "astra.caption.lane_fresh_preflight.v1",
                "candidate_id": self.attempt["candidate_id"],
                "projection_sha256": hashlib.sha256(projection_raw).hexdigest(),
                "snapshot": {
                    "source_branch": "astra-state",
                    "source_commit": "d" * 40,
                    "sha256": "e" * 64,
                },
            }
            path.write_text(json.dumps(report))
            identity = validate_recovery_evidence(self.attempt, self.result)
            platform = {"candidate_sha256": "1" * 64, "video_sha256": "a" * 64, "captions_sha256": "2" * 64}
            self.assertEqual(validate_fresh_snapshot_binding(identity, path, root, platform)["source_commit"], "d" * 40)
            for bad in (
                dict(report, candidate_id="other"),
                dict(report, snapshot=dict(report["snapshot"], source_branch="main")),
                dict(report, snapshot=dict(report["snapshot"], sha256="invalid")),
                dict(report, snapshot=dict(report["snapshot"], source_commit="invalid")),
                dict(report, projection_sha256="c" * 64),
            ):
                path.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    validate_fresh_snapshot_binding(identity, path, root, platform)
            altered_projection = dict(projection, video_sha256="f" * 64)
            altered_raw = json.dumps(altered_projection).encode("utf-8")
            (root / "publisher-candidate-projection.json").write_bytes(altered_raw)
            altered_report = dict(report, projection_sha256=hashlib.sha256(altered_raw).hexdigest())
            path.write_text(json.dumps(altered_report))
            with self.assertRaisesRegex(ValueError, "projection_platform_digest_mismatch:video_sha256"):
                validate_fresh_snapshot_binding(identity, path, root, platform)

if __name__ == "__main__":
    unittest.main()
