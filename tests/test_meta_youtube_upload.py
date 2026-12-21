"""No-network tests for the opt-in YouTube uploader."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch
from integrations.meta_youtube_upload import _write_once, _verified_video_snapshot, upload


class YouTubeUploaderTests(unittest.TestCase):
    def test_dry_run_never_uploads(self):
        with tempfile.TemporaryDirectory() as d:
            receipt = Path(d) / "handoff.json"
            receipt.write_text(json.dumps({"title": "Demo", "description": "Test"}))
            with patch("integrations.meta_youtube_upload.verify", return_value={
                "verified": True, "video": "/tmp/test.mp4", "title": "Demo"
            }):
                result = upload(receipt)
            self.assertTrue(result["ready"])
            self.assertFalse(result["uploaded"])
            self.assertEqual(result["mode"], "dry-run")
            self.assertEqual(result["privacy"], "private")

    def test_invalid_receipt_fails_closed(self):
        with patch("integrations.meta_youtube_upload.verify", return_value={
            "verified": False, "error": "Video changed"
        }):
            result = upload(Path("missing.json"), execute=True)
        self.assertFalse(result["uploaded"])
        self.assertFalse(result["ready"])

    def test_execute_requires_token(self):
        with tempfile.TemporaryDirectory() as d:
            receipt = Path(d) / "handoff.json"
            receipt.write_text('{"title":"Demo"}')
            with patch("integrations.meta_youtube_upload.verify", return_value={
                "verified": True, "video": "/tmp/test.mp4", "title": "Demo"
            }):
                with self.assertRaisesRegex(ValueError, "OAuth token"):
                    upload(receipt, execute=True)

    def test_attempt_record_flushes_file_and_directory(self):
        with tempfile.TemporaryDirectory() as d:
            marker = Path(d) / "attempt.json"
            with patch("integrations.meta_youtube_upload.os.fsync", wraps=os.fsync) as sync:
                _write_once(marker, {"status": "consumed"})
            self.assertGreaterEqual(sync.call_count, 2)

    def test_attempt_record_is_exclusive_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            marker = Path(d) / "attempt.json"
            _write_once(marker, {"status": "consumed"})
            original = marker.read_text(encoding="utf-8")
            with self.assertRaises(FileExistsError):
                _write_once(marker, {"status": "retry"})
            self.assertEqual(marker.read_text(encoding="utf-8"), original)

    def test_execute_rejects_a_consumed_attempt_before_credentials(self):
        with tempfile.TemporaryDirectory() as d:
            receipt = Path(d) / "handoff.json"
            receipt.write_text('{"title":"Demo"}')
            marker = Path(str(receipt) + ".youtube-upload-attempt.json")
            marker.write_text('{"status":"attempt_consumed_before_upload_call"}')
            with patch("integrations.meta_youtube_upload.verify", return_value={
                "verified": True, "video": "/tmp/test.mp4", "title": "Demo"
            }):
                with self.assertRaisesRegex(ValueError, "attempt already consumed"):
                    upload(receipt, execute=True)

    def test_execute_rejects_a_recorded_result_before_credentials(self):
        with tempfile.TemporaryDirectory() as d:
            receipt = Path(d) / "handoff.json"
            receipt.write_text('{"title":"Demo"}')
            result = Path(str(receipt) + ".youtube-upload-result.json")
            result.write_text('{"status":"upload_response_received"}')
            with patch("integrations.meta_youtube_upload.verify", return_value={
                "verified": True, "video": "/tmp/test.mp4", "title": "Demo"
            }):
                with self.assertRaisesRegex(ValueError, "attempt already consumed"):
                    upload(receipt, execute=True)

    def test_execute_rejects_a_symlink_attempt_marker(self):
        with tempfile.TemporaryDirectory() as d:
            receipt = Path(d) / "handoff.json"
            receipt.write_text('{"title":"Demo"}')
            target = Path(d) / "existing.json"
            target.write_text('{"status":"consumed"}')
            marker = Path(str(receipt) + ".youtube-upload-attempt.json")
            marker.symlink_to(target)
            with patch("integrations.meta_youtube_upload.verify", return_value={
                "verified": True, "video": "/tmp/test.mp4", "title": "Demo"
            }):
                with self.assertRaisesRegex(ValueError, "attempt already consumed"):
                    upload(receipt, execute=True)

    def test_transfer_failure_is_recorded_and_blocks_retry(self):
        with tempfile.TemporaryDirectory() as d:
            receipt = Path(d) / "handoff.json"
            receipt.write_text('{"title":"Demo"}')
            token = Path(d) / "token.json"
            token.write_text("{}")
            attempt = Path(str(receipt) + ".youtube-upload-attempt.json")
            result = Path(str(receipt) + ".youtube-upload-result.json")

            class FakeCredentials:
                valid = True
                refresh_token = "test-refresh-token"
                expired = False

                @classmethod
                def from_authorized_user_file(cls, *_args, **_kwargs):
                    return cls()

            class FakeChunkRequest:
                calls = 0

                def next_chunk(self):
                    self.calls += 1
                    self_test.assertTrue(attempt.is_file(), "attempt must be consumed before transfer")
                    raise TimeoutError("simulated transfer timeout")

            request = FakeChunkRequest()

            class FakeService:
                def channels(self):
                    return self

                def list(self, **_kwargs):
                    return self

                def execute(self):
                    return {"items": [{"id": "channel-1"}]}

                def videos(self):
                    return self

                def insert(self, **_kwargs):
                    return request

            def module(name):
                item = ModuleType(name)
                item.__path__ = []
                return item

            google = module("google")
            oauth2 = module("google.oauth2")
            credentials_module = module("google.oauth2.credentials")
            credentials_module.Credentials = FakeCredentials
            auth = module("google.auth")
            transport = module("google.auth.transport")
            requests_module = module("google.auth.transport.requests")
            requests_module.Request = type("Request", (), {})
            google.oauth2 = oauth2
            oauth2.credentials = credentials_module
            google.auth = auth
            auth.transport = transport
            transport.requests = requests_module

            googleapiclient = module("googleapiclient")
            discovery = module("googleapiclient.discovery")
            discovery.build = lambda *_args, **_kwargs: FakeService()
            http = module("googleapiclient.http")
            http.MediaFileUpload = lambda *_args, **_kwargs: object()
            googleapiclient.discovery = discovery
            googleapiclient.http = http

            modules = {
                "google": google,
                "google.oauth2": oauth2,
                "google.oauth2.credentials": credentials_module,
                "google.auth": auth,
                "google.auth.transport": transport,
                "google.auth.transport.requests": requests_module,
                "googleapiclient": googleapiclient,
                "googleapiclient.discovery": discovery,
                "googleapiclient.http": http,
            }
            video = Path(d) / "video.mp4"
            video.write_bytes(b"verified test video")
            import hashlib
            checked = {
                "verified": True,
                "video": str(video),
                "title": "Demo",
                "sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
            }
            self_test = self
            with patch.dict(sys.modules, modules):
                with patch.dict(os.environ, {"ASTRA_YOUTUBE_CHANNEL_ID": "channel-1"}):
                    with patch("integrations.meta_youtube_upload.verify", return_value=checked):
                        with self.assertRaisesRegex(RuntimeError, "outcome is indeterminate"):
                            upload(receipt, token=token, execute=True)
                        self.assertTrue(attempt.is_file())
                        recorded = json.loads(result.read_text(encoding="utf-8"))
                        self.assertEqual(recorded["status"], "upload_outcome_indeterminate_or_failed")
                        self.assertFalse(recorded["automatic_retry"])
                        with self.assertRaisesRegex(ValueError, "attempt already consumed"):
                            upload(receipt, token=token, execute=True)
            self.assertEqual(request.calls, 1)

    def test_successful_response_is_recorded_without_retry(self):
        with tempfile.TemporaryDirectory() as d:
            receipt = Path(d) / "handoff.json"
            receipt.write_text('{"title":"Demo"}')
            token = Path(d) / "token.json"
            token.write_text("{}")
            attempt = Path(str(receipt) + ".youtube-upload-attempt.json")
            result = Path(str(receipt) + ".youtube-upload-result.json")

            class FakeCredentials:
                valid = True
                refresh_token = "test-refresh-token"
                expired = False

                @classmethod
                def from_authorized_user_file(cls, *_args, **_kwargs):
                    return cls()

            class FakeRequest:
                calls = 0

                def next_chunk(self):
                    self.calls += 1
                    self_test.assertTrue(attempt.is_file(), "attempt must be consumed before transfer")
                    return None, {"id": "abcdefghijk"}

            request = FakeRequest()

            class FakeService:
                def channels(self):
                    return self

                def list(self, **_kwargs):
                    return self

                def execute(self):
                    return {"items": [{"id": "channel-1"}]}

                def videos(self):
                    return self

                def insert(self, **_kwargs):
                    return request

            def module(name):
                item = ModuleType(name)
                item.__path__ = []
                return item

            google = module("google")
            oauth2 = module("google.oauth2")
            credentials_module = module("google.oauth2.credentials")
            credentials_module.Credentials = FakeCredentials
            auth = module("google.auth")
            transport = module("google.auth.transport")
            requests_module = module("google.auth.transport.requests")
            requests_module.Request = type("Request", (), {})
            google.oauth2 = oauth2
            oauth2.credentials = credentials_module
            google.auth = auth
            auth.transport = transport
            transport.requests = requests_module

            googleapiclient = module("googleapiclient")
            discovery = module("googleapiclient.discovery")
            discovery.build = lambda *_args, **_kwargs: FakeService()
            http = module("googleapiclient.http")
            http.MediaFileUpload = lambda *_args, **_kwargs: object()
            googleapiclient.discovery = discovery
            googleapiclient.http = http

            modules = {
                "google": google,
                "google.oauth2": oauth2,
                "google.oauth2.credentials": credentials_module,
                "google.auth": auth,
                "google.auth.transport": transport,
                "google.auth.transport.requests": requests_module,
                "googleapiclient": googleapiclient,
                "googleapiclient.discovery": discovery,
                "googleapiclient.http": http,
            }
            video = Path(d) / "video.mp4"
            video.write_bytes(b"verified test video")
            import hashlib
            checked = {
                "verified": True,
                "video": str(video),
                "title": "Demo",
                "sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
            }
            self_test = self
            with patch.dict(sys.modules, modules):
                with patch.dict(os.environ, {"ASTRA_YOUTUBE_CHANNEL_ID": "channel-1"}):
                    with patch("integrations.meta_youtube_upload.verify", return_value=checked):
                        uploaded = upload(receipt, token=token, execute=True)
            self.assertEqual(request.calls, 1)
            self.assertEqual(uploaded["video_id"], "abcdefghijk")
            self.assertTrue(uploaded["uploaded"])
            recorded = json.loads(result.read_text(encoding="utf-8"))
            self.assertEqual(recorded["status"], "upload_response_received")
            self.assertEqual(recorded["video_id"], "abcdefghijk")
            self.assertFalse(recorded["automatic_retry"])
            self.assertTrue(attempt.is_file())

    def test_snapshot_is_hash_verified_and_matches_source(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / "source.mp4"
            snapshot = Path(d) / "snapshot.mp4"
            source.write_bytes(b"verified media bytes")
            expected = hashlib.sha256(source.read_bytes()).hexdigest()
            _verified_video_snapshot(source, snapshot, expected)
            self.assertEqual(snapshot.read_bytes(), source.read_bytes())
            self.assertEqual(snapshot.stat().st_mode & 0o777, 0o600)

    def test_snapshot_rejects_changed_media_and_removes_bad_copy(self):
        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / "source.mp4"
            snapshot = Path(d) / "snapshot.mp4"
            source.write_bytes(b"changed media")
            with self.assertRaisesRegex(ValueError, "changed while creating"):
                _verified_video_snapshot(source, snapshot, "0" * 64)
            self.assertFalse(snapshot.exists())

    def test_snapshot_never_overwrites_existing_destination(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / "source.mp4"
            snapshot = Path(d) / "snapshot.mp4"
            source.write_bytes(b"media")
            snapshot.write_bytes(b"preserve")
            expected = hashlib.sha256(source.read_bytes()).hexdigest()
            with self.assertRaises(FileExistsError):
                _verified_video_snapshot(source, snapshot, expected)
            self.assertEqual(snapshot.read_bytes(), b"preserve")

    def test_invalid_privacy_rejected(self):
        with self.assertRaisesRegex(ValueError, "privacy"):
            upload(Path("missing.json"), privacy="everyone")

    def test_dry_run_needs_no_channel_configuration(self):
        with tempfile.TemporaryDirectory() as d:
            receipt = Path(d) / "handoff.json"
            receipt.write_text('{"title":"Demo"}')
            with patch("integrations.meta_youtube_upload.verify", return_value={
                "verified": True, "video": "/tmp/test.mp4", "title": "Demo"
            }):
                with patch.dict("os.environ", {}, clear=True):
                    result = upload(receipt)
            self.assertEqual(result["mode"], "dry-run")
            self.assertFalse(result["uploaded"])


if __name__ == "__main__":
    unittest.main()
