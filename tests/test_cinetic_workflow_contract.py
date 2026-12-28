"""Guard the isolated Cinetic workflow from publisher coupling or moving pins."""

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/cinetic-isolated-evaluation.yml"


class CineticWorkflowContractTests(unittest.TestCase):
    def test_workflow_is_pinned_read_only_and_secret_free(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("contents: read", text)
        self.assertIn("07e41b240ad41e3831732b2257e491882b6c4ef3", text)
        self.assertIn("persist-credentials: false", text)
        self.assertIn("python third_party/cinetic/evals/studio.py", text)
        self.assertIn("--only-binary=:all:", text)
        self.assertNotIn("secrets.", text)
        self.assertNotIn("YOUTUBE", text.upper())
        self.assertNotIn("astra-v2-publish", text)
        self.assertNotIn("workflow_run:", text)

    def test_batch_cinetic_canary_is_explicitly_opt_in_and_review_only(self):
        batch = (ROOT / ".github/workflows/astra-parallel-caption-batch.yml").read_text(encoding="utf-8")
        self.assertIn("run_cinetic_review:", batch)
        self.assertIn("default: false", batch)
        self.assertIn("inputs.run_cinetic_review", batch)
        self.assertIn("--source-mp4", batch)
        self.assertIn("--captions-json", batch)
        self.assertIn("renderer_acceptance_gate.py", batch)
        self.assertIn("continue-on-error: true", batch)
        self.assertIn("persist-credentials: false", batch)
        self.assertNotIn("YOUTUBE_OAUTH", batch.upper())
        self.assertNotIn("YOUTUBE_TOKEN", batch.upper())
        self.assertNotIn("astra-v2-publish", batch)

    def test_performance_renderer_exports_scene_timing_sidecar_for_canary(self):
        pipeline = (ROOT / "astra_v2/caption_short_pipeline.py").read_text(encoding="utf-8")
        contract = (ROOT / "astra_v2/performance_short_contract.py").read_text(encoding="utf-8")
        self.assertIn("_write_scene_caption_manifest(output_path, result)", pipeline)
        self.assertIn('"source_scene_id": str(scene.get("scene_id")', contract)
        self.assertIn('"start": start, "end": end, "caption": caption, "scene_id": scene_id', pipeline)
        self.assertIn('with_suffix(".captions.json")', pipeline)

    def test_upstream_tooling_does_not_enter_production_requirements(self):
        requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertNotIn("skia-python", requirements)
        self.assertNotIn("uharfbuzz", requirements)
        self.assertNotIn("playwright", requirements.lower())


if __name__ == "__main__":
    unittest.main()
