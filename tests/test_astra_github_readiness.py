"""Static guardrails for ASTRA's zero-cost GitHub production workflows.

These tests use only the Python standard library and run without API secrets.
They intentionally do not claim end-to-end render or upload success.
"""
from __future__ import annotations

import re
import unittest
from datetime import datetime, timedelta, timezone

from tools.astra_asset_pack_watch import (inspect_artifacts, pinned_run_id,
                                          pinned_cinematic_intake_run_id)
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLISH = ROOT / ".github/workflows/astra-v2-publish.yml"
PRELOAD = ROOT / ".github/workflows/astra-v2-preload.yml"
LONGFORM = ROOT / ".github/workflows/astra-v2-longform.yml"
REQUIREMENTS = ROOT / "requirements.txt"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def visual_pack_run_id(source: str) -> str:
    match = re.search(r"(?m)^\s+run-id:\s*(\d+)\s*$", source)
    if not match:
        raise AssertionError("pinned visual-pack artifact run ID missing")
    return match.group(1)


class GithubReadinessTests(unittest.TestCase):
    def test_diagnostic_import_dependencies_precede_publisher_early_tests(self):
        publisher = read(PUBLISH)
        installer = publisher.index("- name: Install lightweight publisher diagnostic dependencies")
        tests = publisher.index("- name: Test queue and OAuth diagnostics")
        preflight = publisher.index("- name: Reconcile pending uploads and check schedule")
        self.assertLess(installer, tests)
        self.assertLess(tests, preflight)
        self.assertIn("ASTRA_EARLY_IMPORTS=ready", publisher)
        requirements = read(REQUIREMENTS)
        for pinned in ("httpx==0.29.0", "Pillow==12.3.0",
                       "numpy==2.4.6", "imageio-ffmpeg==0.8.2"):
            self.assertIn(pinned, requirements)
            self.assertIn(pinned, publisher)

    def test_legacy_preload_workflow_is_disabled_and_verified_publisher_is_separate(self):
        preload, longform, publisher = map(read, (PRELOAD, LONGFORM, PUBLISH))
        self.assertIn("workflow_dispatch:", preload)
        self.assertIn("  prepare-visual-pack:\n    if: false", preload)
        self.assertIn("  preload:\n    if: false", preload)
        self.assertNotIn("schedule:", preload)
        # Long-form render lane: schedule + manual dispatch are intentional
        # (Lokesh automation mandate); the job itself stays main-only and
        # publishing still goes through the verified publisher gates.
        self.assertIn("workflow_dispatch:", longform)
        self.assertIn("schedule:", longform)
        self.assertIn("github.ref == 'refs/heads/main'", longform)
        self.assertIn("workflow_run:", longform)
        self.assertIn("workflow_dispatch:", publisher)  # explicit recovery remains available
        self.assertIn("repository_dispatch:", publisher)
        self.assertIn("types: [astra-publish-due]", publisher)
        self.assertNotIn("if: false", publisher)
        self.assertNotIn("schedule:", publisher)
        self.assertIn("lane: [0, 1, 2, 3, 4, 5, 6, 7, 8]", preload)
        self.assertIn("ASTRA_PRELOAD_LANES: '9'", preload)
        self.assertIn("cancel-in-progress: false", preload)
        self.assertIn("group: astra-shared-state-writer", publisher)
        self.assertIn("cancel-in-progress: false", publisher)
        watchdog = read(ROOT / ".github/workflows/astra-schedule-watchdog.yml")
        self.assertIn("ASTRA_CAPTION_WORKFLOW: astra-parallel-caption-batch.yml", watchdog)
        self.assertIn("never preloads story/video assets", watchdog)
        health_watch = read(ROOT / ".github/workflows/astra-v2-health-watch.yml")
        # The separate health watch is diagnostic only; it must not disable
        # workflows or cancel publisher runs.
        self.assertNotIn("gh workflow disable", health_watch)
        self.assertNotIn("gh run cancel", health_watch)
        self.assertNotIn("astra-v2-preload.yml", health_watch)
        self.assertNotIn("gh api", health_watch)
        self.assertIn("legacy_preload_disabled_by_policy", health_watch)

    def test_all_production_paths_pin_the_same_artwork_pack(self):
        publisher, preload, longform = map(read, (PUBLISH, PRELOAD, LONGFORM))
        self.assertEqual(len({visual_pack_run_id(s) for s in
                              (publisher, preload, longform)}), 1)
        for source in (publisher, preload, longform):
            self.assertIn("--expected 3200", source)
            self.assertIn("astra-original-visual-pack", source)
        self.assertIn("ASTRA_ASSET_PACK_ENABLED: ${{ vars.ASTRA_ASSET_PACK_ENABLED || '1' }}", preload)
        self.assertIn("ASTRA_ASSET_PACK_ENABLED: '1'", publisher)

    def test_approved_cinematic_intake_is_pinned_only_by_episode_workflows(self):
        run_id = pinned_cinematic_intake_run_id(ROOT)
        self.assertGreater(run_id, 0)
        self.assertEqual(pinned_run_id(ROOT), run_id)
        episode_workflows = (
            ROOT / ".github/workflows/astra-fiction-episode-render-audit.yml",
            ROOT / ".github/workflows/astra-fiction-episode-two-render-audit.yml",
            ROOT / ".github/workflows/astra-fiction-episode-three-render-audit.yml",
        )
        for workflow in episode_workflows:
            source = read(workflow)
            self.assertIn("astra-cinematic-background-review-pack", source)
            self.assertIn("Download pinned user-approved episode artwork", source)
        for workflow in (PUBLISH, PRELOAD):
            source = read(workflow)
            self.assertNotIn("astra-cinematic-background-review-pack", source)
            self.assertNotIn("Download pinned user-approved episode artwork", source)

    def test_image_validation_import_precedes_artifact_restoration(self):
        # Both media preload lanes download and validate the pinned pack
        # before their full renderer dependencies, so Pillow is not optional.
        for workflow in (PRELOAD, LONGFORM):
            with self.subTest(workflow=workflow.name):
                source = read(workflow)
                # Preload has a prepare job that downloads and republishes the
                # archive without opening its image files. Validate ordering
                # within the matrix lane, where Pillow is imported.
                scoped = source.split("  preload:", 1)[1] if workflow == PRELOAD else source
                minimal = scoped.index("- name: Install pinned asset validation dependency")
                download = scoped.index("- name: Download reviewed visual pack from this workflow run") if workflow == PRELOAD else scoped.index("- name: Download reviewed reusable visual pack")
                restore = scoped.index("- name: Verify restored reusable visual pack")
                full = scoped.index("- name: Install rendering stack") if workflow == PRELOAD else scoped.index("- name: Install free rendering dependencies")
                self.assertLess(minimal, download)
                self.assertLess(download, restore)
                self.assertLess(restore, full)
                self.assertIn("Pillow==12.3.0", source)
                self.assertIn("ASTRA_ASSET_VALIDATION_IMPORT=ready", source)

    def test_publisher_keeps_independent_signed_video_review_optional(self):
        publisher = read(PUBLISH)
        self.assertIn("ASTRA_REQUIRE_INDEPENDENT_VIDEO_REVIEW: '0'", publisher)
        self.assertNotRegex(publisher, r"(?m)^\s+ASTRA_SEMANTIC_REVIEW_PUBLIC_KEY:")
        # The optional verifier remains available for deliberate future use.
        self.assertIn("semantic_video_review", read(ROOT / "astra_v2/run.py"))

    def test_preload_media_probe_uses_pinned_pyav_without_system_apt(self):
        preload = read(PRELOAD)
        requirements = read(REQUIREMENTS)
        self.assertIn("av==18.1.1", requirements)
        self.assertIn("ASTRA_PYAV_REAL_MP4_DECODE_SMOKE=passed", preload)
        self.assertIn("import av", preload)
        self.assertIn("media.decode(video=0)", preload)
        self.assertIn("media.decode(audio=0)", preload)
        self.assertIn("test_astra_pyav_media_inspection.py", preload)
        self.assertNotIn("apt-get", preload)
        self.assertNotRegex(preload, r"(?m)^\s*ffprobe(?:\s|$)")
        self.assertNotIn('["ffprobe"', preload)
        self.assertLess(preload.index("ASTRA_PYAV_REAL_MP4_DECODE_SMOKE=passed"),
                        preload.index("- name: Refresh free licensed visual icon cache"))

    def test_visual_pack_expiry_and_missing_artifacts_fail_closed(self):
        now = datetime(2026, 10, 25, tzinfo=timezone.utc)
        def item(days):
            return {"artifacts": [{"name": "astra-original-visual-pack",
                                   "id": 123, "size_in_bytes": 1024,
                                   "expired": False,
                                   "expires_at": (now + timedelta(days=days)).isoformat()}]}
        self.assertEqual(inspect_artifacts(item(15), now=now)["status"], "ok")
        self.assertEqual(inspect_artifacts(item(5), now=now)["status"], "renewal_required")
        self.assertEqual(inspect_artifacts(item(-1), now=now)["status"], "expired")
        self.assertEqual(inspect_artifacts({"artifacts": []}, now=now)["status"], "missing_or_duplicate")
        self.assertGreater(pinned_run_id(ROOT), 0)

    def test_preload_has_zero_spend_fallback_and_visible_result_summary(self):
        preload = read(PRELOAD)
        publisher = read(PUBLISH)
        self.assertIn("ASTRA_OMNIROUTE_ORDER: 'gemini,groq,openrouter'", preload)
        self.assertIn("vars.ASTRA_GROQ_FREE_CONFIRMED", preload)
        self.assertIn("ASTRA_GROQ_MODEL: 'openai/gpt-oss-120b'", preload)
        self.assertIn("ASTRA_OPENROUTER_MODEL: 'openrouter/free'", preload)
        self.assertIn("ASTRA_OPENROUTER_ENABLED: ${{ matrix.lane == 0 && vars.ASTRA_OPENROUTER_FREE_CONFIRMED == '1' && '1' || '0' }}", preload)
        self.assertIn("ASTRA_OPENROUTER_ENABLED: '1'", publisher)
        self.assertIn("secrets.OPENROUTER_API_KEY", preload)
        self.assertIn("- name: Show readable preload result", preload)
        self.assertIn("ASTRA_STORY_SELECTION", preload)
        self.assertIn("- name: Archive readable preload result", preload)

    def test_failed_preload_reconciles_existing_uploads_without_publishing(self):
        workflow = read(ROOT / ".github/workflows/astra-v2-reconcile-failed-preload.yml")
        controller = read(ROOT / "astra_v2/reconcile_only.py")
        self.assertIn("workflow_run:", workflow)
        publisher = read(PUBLISH)
        self.assertIn("repository_dispatch:", publisher)
        self.assertIn("astra-publish-due", publisher)
        self.assertIn("github.event.workflow_run.conclusion != 'success'", workflow)
        self.assertIn("python -m astra_v2.reconcile_only", workflow)
        self.assertIn("ASTRA_CHANNEL: rayvan", workflow)
        self.assertIn("if not state[\"pending\"]:", controller)
        self.assertIn("reconcile_pending(youtube, state, channel_name)", controller)
        self.assertNotIn("youtube.upload(", controller)
        self.assertNotIn("make_candidate(", controller)
        self.assertIn("group: astra-shared-state-writer", workflow)
        self.assertIn("cancel-in-progress: false", workflow)

    def test_longform_publishing_is_enabled_but_remains_quality_gated(self):
        publisher, longform = read(PUBLISH), read(LONGFORM)
        controller = read(ROOT / "astra_v2/run.py")
        self.assertIn("ASTRA_LONG_ENABLED: '1'", publisher)
        self.assertIn("ASTRA_LONG_ONLY: '1'", longform)
        self.assertIn("longform_candidate_due", controller)
        self.assertIn("spacing_hours=12", controller)
        self.assertIn("ASTRA_OPENAI_ALLOW_PAID_API: '0'", publisher)
        self.assertIn("ASTRA_OPENAI_ALLOW_PAID_API: '0'", longform)
        preload = read(PRELOAD)
        self.assertIn("ASTRA_GEMINI_RENDERER_AWARE_WRITING: '1'", preload)


    def test_pending_status_poller_only_reconciles_existing_uploads_without_preload(self):
        workflow = read(ROOT / ".github/workflows/astra-v2-pending-status-poller.yml")
        controller = read(ROOT / "astra_v2/reconcile_only.py")
        self.assertIn("- cron: '*/5 * * * *'", workflow)
        self.assertIn("python -m astra_v2.reconcile_only", workflow)
        self.assertNotIn("pending_preload_wake", controller)
        self.assertNotIn("astra-v2-preload.yml", workflow)
        self.assertNotIn("actions: write", workflow)
        self.assertIn("Confirm preload remains disabled", workflow)
        self.assertIn("group: astra-shared-state-writer", workflow)
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertNotIn("youtube.upload(", controller)
        self.assertNotIn("make_candidate(", controller)


if __name__ == "__main__":
    unittest.main()
