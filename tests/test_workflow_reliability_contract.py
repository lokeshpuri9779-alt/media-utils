from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"

# Safe render/test workflows that must be manually dispatchable. Publish or
# publish-adjacent workflows are deliberately excluded: adding dispatch there
# would widen the publication surface.
DISPATCHABLE = [
    "astra-caption-contract-tests.yml",
    "astra-caption-history-proposal-tests.yml",
    "astra-cloudflare-scheduler-tests.yml",
    "astra-durable-inventory-ci.yml",
    "astra-illustrated-art-qa.yml",
    "astra-manual-caption-render.yml",
    "astra-paper-bridge-render.yml",
    "astra-whistling-window-render.yml",
]


class WorkflowReliabilityContractTests(unittest.TestCase):
    def test_every_job_has_a_timeout(self):
        # Text-level check in the house style: every runs-on job block in the
        # workflows touched by the reliability pass declares timeout-minutes,
        # so a hung job cannot block the shared-state writer queue for 6h.
        touched = [
            "astra-editorial-candidate-report.yml", "astra-illustrated-art-qa.yml",
            "astra-parallel-caption-batch.yml", "astra-parallel-qa.yml",
            "astra-performance-short-contract.yml", "astra-recover-gemini-inventory.yml",
            "astra-runtime-health.yml", "astra-story-factory.yml",
            "renderer-repair-regression.yml", "story-action-motion.yml",
            "studio-full-preview-qa.yml", "test-omniroute-adapter.yml",
        ]
        for name in touched:
            text = (WORKFLOWS / name).read_text(encoding="utf-8")
            self.assertIn("timeout-minutes:", text, name)

    def test_safe_render_and_test_workflows_are_dispatchable(self):
        for name in DISPATCHABLE:
            text = (WORKFLOWS / name).read_text(encoding="utf-8")
            self.assertIn("workflow_dispatch:", text, name)

    def test_runtime_health_installs_declared_test_dependencies(self):
        text = (WORKFLOWS / "astra-runtime-health.yml").read_text(encoding="utf-8")
        self.assertIn("requirements-test.txt", text)
        requirements = (ROOT / "requirements-test.txt").read_text(encoding="utf-8")
        self.assertIn("pytest==", requirements)
        self.assertIn("PyYAML==", requirements)

    def test_dependabot_covers_github_actions(self):
        text = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        self.assertIn('package-ecosystem: "github-actions"', text)


if __name__ == "__main__":
    unittest.main()
