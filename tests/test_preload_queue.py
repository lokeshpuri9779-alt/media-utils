"""Preload queue integrity, provenance and duplicate regression tests."""
import base64
import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from astra_v2 import preload_queue as queue


class PreloadQueueTests(unittest.TestCase):
    def test_artifacts_only_from_main_and_not_expired(self):
        entries = {"artifacts": [
            {"id": 1, "name": "astra-preloaded-good", "expired": False,
             "workflow_run": {"head_branch": "main"}},
            {"id": 2, "name": "astra-preloaded-evil", "expired": False,
             "workflow_run": {"head_branch": "attacker"}},
            {"id": 3, "name": "astra-preloaded-old", "expired": True,
             "workflow_run": {"head_branch": "main"}},
        ]}
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "owner/repo"}):
            with patch.object(queue, "_api", return_value=entries):
                self.assertEqual(queue.candidate_ids(), {"good"})

    def test_no_repository_means_empty_queue(self):
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": ""}):
            self.assertEqual(queue.artifacts(), [])

    def test_duplicate_id_is_never_downloaded(self):
        entry = {"id": 12, "name": "astra-preloaded-used",
                 "created_at": "2026-10-08T00:00:00Z",
                 "workflow_run": {"head_branch": "main", "id": 8}}
        with patch.object(queue, "artifacts", return_value=[entry]):
            with patch.object(queue, "_api") as api:
                self.assertIsNone(queue.take({"used"}, set(), "/tmp/unused.mp4"))
                api.assert_not_called()

    def test_untrusted_run_is_rejected_before_download(self):
        entry = {"id": 12, "name": "astra-preloaded-new",
                 "created_at": "2026-10-08T00:00:00Z",
                 "workflow_run": {"head_branch": "main", "id": 8}}
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "owner/repo"}):
            with patch.object(queue, "artifacts", return_value=[entry]):
                with patch.object(queue, "_api", return_value={
                    "conclusion": "success", "head_branch": "main",
                    "name": "Untrusted third-party workflow"}):
                    with patch("subprocess.run") as proc:
                        self.assertIsNone(queue.take(set(), set(), "/tmp/unused.mp4"))
                        proc.assert_not_called()

    def test_inventory_eligibility_rejects_untrusted_and_consumed(self):
        entries = [
            {"name": "astra-preloaded-consumed", "workflow_run": {"id": 1}},
            {"name": "astra-preloaded-ready", "workflow_run": {"id": 2}},
            {"name": "astra-preloaded-untrusted", "workflow_run": {"id": 3}},
            {"name": "astra-preloaded-ready", "workflow_run": {"id": 2}},
        ]
        def lookup(path):
            return {"conclusion": "success", "head_branch": "main",
                    "name": ("ASTRA V2 - Preload Approved Videos"
                             if path.endswith("/2") else "Other")}
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "owner/repo"}):
            with patch.object(queue, "artifacts", return_value=entries):
                with patch.object(queue, "_artifact_fresh", return_value=True):
                    with patch.object(queue, "_api", side_effect=lookup) as api:
                        result = queue.inventory_eligibility_snapshot({"consumed"})
        self.assertEqual(result["preflight_eligible"], 1)
        self.assertEqual(result["excluded"], 2)
        self.assertEqual(result["untrusted_run"], 1)
        self.assertEqual(api.call_count, 2)
        self.assertIn("not_verified", result["verification"])

    def test_inventory_preflight_accepts_trusted_long_form_workflow(self):
        entries = [{"name": "astra-preloaded-long-video",
                    "workflow_run": {"id": 88}}]
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "owner/repo"}):
            with patch.object(queue, "artifacts", return_value=entries):
                with patch.object(queue, "_artifact_fresh", return_value=True):
                    with patch.object(queue, "_api", return_value={
                        "conclusion": "success", "head_branch": "main",
                        "name": "ASTRA V2 - Long-form Preload"}):
                        result = queue.inventory_eligibility_snapshot()
        self.assertEqual(result["preflight_eligible"], 1)

    def test_integrity_sample_zero_budget_does_not_download(self):
        with patch.object(queue, "inventory_eligibility_snapshot",
                          return_value={"preflight_eligible": 7}):
            with patch.object(queue, "artifacts") as artifacts:
                result = queue.package_integrity_snapshot(max_packages=0)
        self.assertEqual(result["checked"], 0)
        self.assertEqual(result["uninspected"], 7)
        self.assertEqual(result["integrity_passed"], 0)
        artifacts.assert_not_called()

    def test_prepare_includes_integrity_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "render.mp4"
            video.write_bytes(b"safe-media-test")
            candidate = {"content_id": "story-1", "title": "New story",
                         "description": "Original", "synthetic": True,
                         "genre": "fiction", "format": "short", "renderer": "studio-7.3.0",
                         "caption_qa": {"status": "pass", "burned_in": True,
                                        "scene_count": 2, "covered_scenes": 2,
                                        "covered_words": 8, "caption_phrases": 3}}
            with patch("astra_v2.creative.inspect_video", return_value={
                "seconds": 12, "width": 1080, "height": 1920, "size": 15}):
                folder = queue.prepare(video, candidate)
            meta = json.loads((folder / "candidate.json").read_text())
            self.assertEqual(meta["sha256"], hashlib.sha256(b"safe-media-test").hexdigest())
            self.assertEqual((folder / "video.mp4").read_bytes(), b"safe-media-test")


    def test_long_form_queue_requires_registry_receipt_bound_to_exact_render(self):
        candidate = {"format": "long", "content_id": "episode-123", "sha256": "a" * 64}
        receipt = {
            "schema_version": 1, "status": "validated_approval",
            "approved_for_publication": True, "source_run_id": "12345",
            "source_artifact_name": "astra-longform-visual-review-12345-0",
            "approved_by_github_actor": "reviewer",
            "approval_workflow_run_id": "67890", "content_id": "episode-123",
            "render_sha256": "a" * 64,
            "validation": {"pass": True, "status": "approved",
                           "content_id": "episode-123", "render_sha256": "a" * 64,
                           "reviewed_scene_count": 2, "expected_scene_count": 2},
        }
        source = {"id": 12345, "name": "ASTRA V2 - Preload Approved Videos",
                  "head_branch": "main", "conclusion": "success"}
        approval = {"id": 67890, "name": "ASTRA Long-form Review Approval",
                    "event": "workflow_dispatch", "head_branch": "main",
                    "conclusion": "success", "actor": {"login": "reviewer"}}
        stored = {"content": base64.b64encode(json.dumps(receipt).encode()).decode()}
        artifact_listing = {"artifacts": [{
            "id": 99, "name": "astra-validated-longform-review-12345",
            "expired": False, "size_in_bytes": 4096,
        }]}
        archive_bytes = io.BytesIO()
        with zipfile.ZipFile(archive_bytes, "w") as zipped:
            zipped.writestr("validated-review-receipt.json", json.dumps(receipt))
        downloaded = Mock(returncode=0, stdout=archive_bytes.getvalue())
        with patch.object(queue, "_api", side_effect=[stored, approval, artifact_listing]):
            with patch.object(queue.subprocess, "run", return_value=downloaded):
                self.assertIsNone(queue._longform_visual_approval_rejection(
                    candidate, source, "owner/repo", {}))
        changed = dict(candidate, sha256="b" * 64)
        with patch.object(queue, "_api", side_effect=[stored, approval, artifact_listing]):
            with patch.object(queue.subprocess, "run", return_value=downloaded):
                self.assertEqual(queue._longform_visual_approval_rejection(
                    changed, source, "owner/repo", {}), "approval_render_hash_mismatch")

    def test_registry_receipt_must_match_approval_run_artifact(self):
        candidate = {"format": "long", "content_id": "episode-123", "sha256": "a" * 64}
        receipt = {"source_run_id": "12345", "approval_workflow_run_id": "67890"}
        stored = {"content": base64.b64encode(json.dumps(receipt).encode()).decode()}
        approval = {"id": 67890}
        listing = {"artifacts": [{
            "id": 99, "name": "astra-validated-longform-review-12345",
            "expired": False, "size_in_bytes": 100,
        }]}
        other = io.BytesIO()
        with zipfile.ZipFile(other, "w") as zipped:
            zipped.writestr("validated-review-receipt.json", json.dumps({"content_id": "tampered"}))
        with patch.object(queue, "_api", side_effect=[stored, approval, listing]):
            with patch.object(queue.subprocess, "run", return_value=Mock(returncode=0, stdout=other.getvalue())):
                self.assertEqual(queue._longform_visual_approval_rejection(
                    candidate, {"id": 12345}, "owner/repo", {}),
                    "registry_receipt_does_not_match_workflow_artifact")

    def test_long_form_queue_fails_closed_when_registry_is_unavailable(self):
        candidate = {"format": "long", "content_id": "episode-123", "sha256": "a" * 64}
        with patch.object(queue, "_api", side_effect=FileNotFoundError("registry unavailable")):
            result = queue._longform_visual_approval_rejection(
                candidate, {"id": 1}, "owner/repo", {})
        self.assertEqual(result, "approval_registry_unavailable:FileNotFoundError")


if __name__ == "__main__":
    unittest.main()
