import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.upload_manual_caption_short import validate_package


class ManualCaptionUploadValidationTests(unittest.TestCase):
    def make_package(self, root):
        candidate = {
            "content_id": "rayvan-test-caption-story",
            "title": "A Complete Short Story",
            "approved": False,
            "production_ready": False,
            "published": False,
            "performance_scenes": [{"role": "payoff", "speech": "A complete story sentence."}],
        }
        candidate_path = root / "candidate.json"
        candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
        artifact = root / "artifact"
        artifact.mkdir()
        video = artifact / "rayvan-short.mp4"
        video.write_bytes(b"test-mp4-bytes")
        captions_path = artifact / "rayvan-short.captions.json"
        captions = {
            "caption_timing_method": "character_weighted_estimate_not_forced_alignment",
            "burned_in": True,
            "caption_coverage_complete": True,
            "duration_profile_within_range": True,
            "duration_seconds": 40.0,
            "captioned_words": 4,
            "captions": [{"caption": "A complete story sentence.", "start": 0.0, "end": 40.0}],
        }
        captions_path.write_text(json.dumps(captions), encoding="utf-8")
        review_path = artifact / "rayvan-short.review.json"
        review = {
            "candidate_id": candidate["content_id"],
            "render": {
                "quality_check": "passed",
                "resolution": "1080x1920",
                "duration_profile_within_range": True,
                "burned_in_captions": True,
                "caption_coverage_complete": True,
                "caption_count": 1,
            },
        }
        review_path.write_text(json.dumps(review), encoding="utf-8")
        approval = {
            "candidate_id": candidate["content_id"],
            "decision": "approve_public_upload",
            "reviewer": "ChatGPT editorial review",
            "review_notes": "The story is coherent, original, complete, and suitable for publication.",
            "candidate_sha256": hashlib.sha256(candidate_path.read_bytes()).hexdigest(),
            "video_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
            "captions_sha256": hashlib.sha256(captions_path.read_bytes()).hexdigest(),
            "tags": ["captioned storytelling", "original short story"],
        }
        approval_path = root / "approval.json"
        approval_path.write_text(json.dumps(approval), encoding="utf-8")
        return candidate_path, approval_path, artifact

    def test_accepts_hash_bound_complete_reviewed_package(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate, approval, artifact = self.make_package(Path(directory))
            with patch("astra_v2.upload_manual_caption_short.probe_video", return_value={
                "streams": [
                    {"codec_type": "video", "width": 1080, "height": 1920},
                    {"codec_type": "audio"},
                ],
                "format": {"duration": "40.0"},
            }):
                result = validate_package(candidate, approval, artifact)
            self.assertEqual(result[0]["content_id"], "rayvan-test-caption-story")
            self.assertTrue(all(result[4].values()))

    def test_rejects_changed_video_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate, approval, artifact = self.make_package(Path(directory))
            (artifact / "rayvan-short.mp4").write_bytes(b"changed")
            with self.assertRaisesRegex(RuntimeError, "video hash"):
                validate_package(candidate, approval, artifact)

    def test_rejects_short_or_orphaned_caption_card(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate, approval, artifact = self.make_package(Path(directory))
            captions_path = artifact / "rayvan-short.captions.json"
            captions = json.loads(captions_path.read_text())
            captions["captions"][0]["caption"] = "Wait."
            captions["captioned_words"] = 1
            captions_path.write_text(json.dumps(captions), encoding="utf-8")
            data = json.loads(approval.read_text())
            data["captions_sha256"] = hashlib.sha256(captions_path.read_bytes()).hexdigest()
            approval.write_text(json.dumps(data), encoding="utf-8")
            with patch("astra_v2.upload_manual_caption_short.probe_video", return_value={
                "streams": [
                    {"codec_type": "video", "width": 1080, "height": 1920},
                    {"codec_type": "audio"},
                ],
                "format": {"duration": "40.0"},
            }):
                with self.assertRaisesRegex(RuntimeError, "readable 3–8 word"):
                    validate_package(candidate, approval, artifact)

    def test_rejects_unfinished_scene_sentence(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate, approval, artifact = self.make_package(Path(directory))
            data = json.loads(candidate.read_text())
            data["performance_scenes"][0]["speech"] = "An unfinished sentence"
            candidate.write_text(json.dumps(data), encoding="utf-8")
            approval_data = json.loads(approval.read_text())
            approval_data["candidate_sha256"] = hashlib.sha256(candidate.read_bytes()).hexdigest()
            approval.write_text(json.dumps(approval_data), encoding="utf-8")
            with patch("astra_v2.upload_manual_caption_short.probe_video", return_value={
                "streams": [
                    {"codec_type": "video", "width": 1080, "height": 1920},
                    {"codec_type": "audio"},
                ],
                "format": {"duration": "40.0"},
            }):
                with self.assertRaisesRegex(RuntimeError, "complete punctuated sentence"):
                    validate_package(candidate, approval, artifact)


if __name__ == "__main__":
    unittest.main()
