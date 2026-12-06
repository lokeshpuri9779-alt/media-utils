import unittest
import json
import tempfile
from pathlib import Path

from longform_visual_review import archive_review_packet, build_review_template, validate_review_packet, validate_visual_review, write_review_packet


class LongformVisualReviewTests(unittest.TestCase):
    def setUp(self):
        self.report = {
            "content_id": "episode-123",
            "render_sha256": "a" * 64,
            "scenes": [
                {"id": "s1", "speech": "A ship enters the harbour.", "visual": "harbour"},
                {"id": "s2", "speech": "The lighthouse guides it.", "visual": "lighthouse"},
            ],
        }

    def test_template_is_pending_and_never_auto_approved(self):
        template = build_review_template(self.report)
        self.assertEqual(template["status"], "pending_review")
        self.assertFalse(template["approved_for_publication"])
        self.assertEqual(template["semantic_quality"], "not_human_verified")
        self.assertEqual(len(template["scenes"]), 2)

    def test_completed_review_is_bound_to_original_report_and_video_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = root / "source.mp4"
            video.write_bytes(b"actual rendered video")
            packet = write_review_packet(self.report, video, root / "packets")
            review_path = Path(packet["manifest_path"])
            review = json.loads(review_path.read_text(encoding="utf-8"))
            review.update(status="approved", approved_for_publication=True)
            for scene in review["scenes"]:
                scene.update(reviewed=True, depicts_narration=True, reviewer="reviewer-1")
            self.assertTrue(validate_review_packet(packet["packet_dir"], review)["pass"])
            rendered = Path(packet["render_path"])
            rendered.write_bytes(rendered.read_bytes() + b"tampered")
            result = validate_review_packet(packet["packet_dir"], review)
            self.assertFalse(result["pass"])
            self.assertEqual(result["status"], "render_hash_mismatch")

    def test_review_rejects_reordered_scenes_and_wrong_scene_count(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = root / "source.mp4"
            video.write_bytes(b"actual rendered video")
            packet = write_review_packet(self.report, video, root / "packets")
            review = json.loads(Path(packet["manifest_path"]).read_text(encoding="utf-8"))
            review.update(status="approved", approved_for_publication=True)
            for scene in review["scenes"]:
                scene.update(reviewed=True, depicts_narration=True, reviewer="reviewer-1")
            review["scenes"].reverse()
            result = validate_review_packet(packet["packet_dir"], review)
            self.assertFalse(result["pass"])
            self.assertIn("visual review scene order does not match original render", result["failures"])
            review["scenes"].reverse()
            review["scene_count"] = 1
            result = validate_review_packet(packet["packet_dir"], review)
            self.assertFalse(result["pass"])
            self.assertIn("visual review scene_count does not match original render", result["failures"])

    def test_review_packet_requires_original_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            packet = root / "packet"
            packet.mkdir()
            result = validate_review_packet(packet, {})
            self.assertFalse(result["pass"])
            self.assertEqual(result["status"], "missing_render_report")

    def test_metadata_only_review_archive_reuses_original_video_artifact(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = root / "source.mp4"
            video.write_bytes(b"actual rendered video")
            packet = write_review_packet(self.report, video, root / "packets")
            archive = root / "metadata-only.zip"
            archive_review_packet(packet["packet_dir"], archive, include_render=False)
            import zipfile
            with zipfile.ZipFile(archive) as zipped:
                self.assertEqual(set(zipped.namelist()), {
                    "visual-review.json", "render-report.json", "REVIEW-INSTRUCTIONS.txt"
                })
                self.assertNotIn("render.mp4", zipped.namelist())

    def test_review_packet_archive_includes_original_render_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = root / "source.mp4"
            video.write_bytes(b"actual rendered video")
            packet = write_review_packet(self.report, video, root / "packets")
            archive = root / "review.zip"
            archive_review_packet(packet["packet_dir"], archive)
            import zipfile
            with zipfile.ZipFile(archive) as zipped:
                self.assertIn("render-report.json", zipped.namelist())
                report = json.loads(zipped.read("render-report.json"))
                self.assertEqual(report["content_id"], "episode-123")
                self.assertEqual(report["render_sha256"], packet["render_sha256"])
                instructions = zipped.read("REVIEW-INSTRUCTIONS.txt").decode("utf-8")
                self.assertIn("Any video change requires a new review packet", instructions)
                self.assertIn("ASTRA Long-form Review Approval", instructions)

    def test_review_cannot_rewrite_original_scene_narration_or_timing(self):
        review = build_review_template(self.report)
        review.update(status="approved", approved_for_publication=True)
        for item in review["scenes"]:
            item.update(reviewed=True, depicts_narration=True, reviewer="editor")
        review["scenes"][0]["narration"] = "A different narrated event."
        review["scenes"][1]["start"] = 999
        result = validate_visual_review(self.report, review)
        self.assertFalse(result["pass"])
        self.assertTrue(any("s1: original narration was modified" in failure
                            for failure in result["failures"]))
        self.assertTrue(any("s2: original start was modified" in failure
                            for failure in result["failures"]))

    def test_missing_review_fails_closed(self):
        result = validate_visual_review(self.report, None)
        self.assertFalse(result["pass"])
        self.assertIn("scene-by-scene visual review is missing", result["failures"])

    def test_every_scene_requires_positive_review(self):
        review = build_review_template(self.report)
        review.update(status="approved", approved_for_publication=True)
        for item in review["scenes"]:
            item.update(reviewed=True, depicts_narration=True, reviewer="editor")
        self.assertTrue(validate_visual_review(self.report, review)["pass"])

    def test_one_unverified_scene_blocks_review(self):
        review = build_review_template(self.report)
        review.update(status="approved", approved_for_publication=True)
        for item in review["scenes"]:
            item.update(reviewed=True, depicts_narration=True, reviewer="editor")
        review["scenes"][1]["depicts_narration"] = False
        result = validate_visual_review(self.report, review)
        self.assertFalse(result["pass"])
        self.assertTrue(any("s2" in failure for failure in result["failures"]))

    def test_duplicate_or_missing_scene_ids_block_review(self):
        review = build_review_template(self.report)
        review.update(status="approved", approved_for_publication=True)
        for item in review["scenes"]:
            item.update(reviewed=True, depicts_narration=True, reviewer="editor")
        review["scenes"][1]["scene_id"] = "s1"
        self.assertFalse(validate_visual_review(self.report, review)["pass"])

    def test_changed_render_hash_invalidates_previous_review(self):
        review = build_review_template(self.report)
        review.update(status="approved", approved_for_publication=True)
        for item in review["scenes"]:
            item.update(reviewed=True, depicts_narration=True, reviewer="editor")
        changed = dict(self.report, render_sha256="b" * 64)
        result = validate_visual_review(changed, review)
        self.assertFalse(result["pass"])
        self.assertIn("visual review SHA-256 fingerprint does not match render", result["failures"])

    def test_packet_persists_render_and_pending_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.mp4"
            source.write_bytes(b"fake-video-bytes")
            result = write_review_packet(self.report, source, root / "packets")
            manifest = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
            persisted = Path(result["render_path"])
            self.assertTrue(persisted.is_file())
            self.assertEqual(persisted.read_bytes(), source.read_bytes())
            self.assertEqual(manifest["render_sha256"], result["render_sha256"])
            self.assertFalse(manifest["approved_for_publication"])
            self.assertEqual(manifest["status"], "pending_review")

    def test_packet_rejects_unsafe_content_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.mp4"
            source.write_bytes(b"video")
            with self.assertRaises(ValueError):
                write_review_packet(dict(self.report, content_id="../escape"), source, Path(tmp) / "packets")

    def test_wrong_episode_review_cannot_be_reused(self):
        review = build_review_template(self.report)
        review.update(status="approved", approved_for_publication=True)
        for item in review["scenes"]:
            item.update(reviewed=True, depicts_narration=True, reviewer="editor")
        review["content_id"] = "different-episode"
        self.assertFalse(validate_visual_review(self.report, review)["pass"])


    def test_pending_packet_can_be_archived_for_ci_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.mp4"
            source.write_bytes(b"fake-video-bytes")
            packet = write_review_packet(self.report, source, root / "packets")
            archive = root / "review-packet.zip"
            result = archive_review_packet(packet["packet_dir"], archive)
            self.assertTrue(archive.is_file())
            self.assertFalse(result["approved_for_publication"])
            with __import__("zipfile").ZipFile(archive) as zipped:
                self.assertEqual(set(zipped.namelist()), {"visual-review.json", "render-report.json", "render.mp4", "REVIEW-INSTRUCTIONS.txt"})
                manifest = json.loads(zipped.read("visual-review.json"))
                self.assertFalse(manifest["approved_for_publication"])

    def test_archive_rejects_modified_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.mp4"
            source.write_bytes(b"fake-video-bytes")
            packet = write_review_packet(self.report, source, root / "packets")
            Path(packet["render_path"]).write_bytes(b"modified")
            with self.assertRaises(ValueError):
                archive_review_packet(packet["packet_dir"], root / "review.zip")


if __name__ == "__main__":
    unittest.main()
