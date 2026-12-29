import hashlib
import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from astra_v2 import agnes_clip_provenance as receipt


class Completed:
    returncode = 0
    stderr = b""

    def __init__(self, stdout):
        self.stdout = stdout


class AgnesClipProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "candidate.mp4"
        self.path.write_bytes(b"local validated candidate")
        self.metadata = {
            "valid": True, "path": str(self.path.resolve()),
            "size_bytes": self.path.stat().st_size,
            "duration_seconds": 5.0, "width": 768, "height": 1152,
            "container": "mov", "video_codec": "h264",
            "audio_streams": 1, "publication_approved": False,
        }

    def tearDown(self):
        self.temp.cleanup()

    def png(self, size=(8, 12)):
        buffer = BytesIO()
        Image.new("RGB", size, (12, 34, 56)).save(buffer, format="PNG")
        return buffer.getvalue()

    def test_receipt_hashes_local_file_and_decoded_samples(self):
        png = self.png()
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            return Completed(png)

        with patch("subprocess.run", side_effect=fake_run):
            result = receipt.build_clip_receipt(
                self.path, task_id="task-42", model="agnes-video-v2.0",
                validation=self.metadata)

        self.assertEqual(result["provider"], "agnes")
        self.assertEqual(result["candidate"]["file_sha256"],
                         hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.assertEqual(len(result["decoded_frame_samples"]), 3)
        self.assertEqual(len(calls), 3)
        self.assertTrue(all("pipe:1" in call for call in calls))
        self.assertFalse(result["publication_approved"])
        self.assertEqual(result["visual_review_status"], "pending")
        self.assertNotIn("video_url", json.dumps(result))

    def test_rejects_unvalidated_or_approving_metadata(self):
        with self.assertRaises(receipt.ClipReceiptError):
            receipt.build_clip_receipt(self.path, task_id="t", model="m",
                                       validation={"valid": False})
        bad = dict(self.metadata, publication_approved=True)
        with self.assertRaises(receipt.ClipReceiptError):
            receipt.build_clip_receipt(self.path, task_id="t", model="m",
                                       validation=bad)

    def test_rejects_file_changed_after_validation(self):
        self.path.write_bytes(b"changed after probe")
        with self.assertRaises(receipt.ClipReceiptError):
            receipt.build_clip_receipt(self.path, task_id="t", model="m",
                                       validation=self.metadata)

    def test_rejects_ffmpeg_decode_failure(self):
        with patch("subprocess.run", return_value=Completed(b"")):
            with self.assertRaisesRegex(receipt.ClipReceiptError, "decode"):
                receipt.build_clip_receipt(self.path, task_id="t", model="m",
                                           validation=self.metadata)

    def test_rejects_invalid_task_and_model(self):
        with self.assertRaises(receipt.ClipReceiptError):
            receipt.build_clip_receipt(self.path, task_id="", model="m",
                                       validation=self.metadata)
        with self.assertRaises(receipt.ClipReceiptError):
            receipt.build_clip_receipt(self.path, task_id="t", model="",
                                       validation=self.metadata)


if __name__ == "__main__":
    unittest.main()
