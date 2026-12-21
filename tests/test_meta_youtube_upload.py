"""No-network tests for the opt-in YouTube uploader."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from integrations.meta_youtube_upload import _write_once, upload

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
