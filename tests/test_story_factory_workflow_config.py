import unittest
from pathlib import Path


class StoryFactoryWorkflowConfigTests(unittest.TestCase):
    def test_provider_workflow_is_manual_and_requires_explicit_confirmation(self):
        workflow = Path(".github/workflows/astra-story-factory.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("confirm_provider_usage:", workflow)
        self.assertIn("inputs.confirm_provider_usage == true", workflow)

    def test_original_and_suffixed_provider_names_are_supported(self):
        workflow = Path(".github/workflows/astra-story-factory.yml").read_text(
            encoding="utf-8"
        )
        names = (
            "ASTRA_OMNI_IMAGE_ENDPOINT",
            "ASTRA_OMNI_IMAGE_MODEL",
            "ASTRA_OMNI_IMAGE_FREE_CONFIRMED",
            "ASTRA_OMNI_IMAGE_API_KEY",
            "ASTRA_OMNI_IMAGE_FALLBACK_ENDPOINT",
            "ASTRA_OMNI_IMAGE_FALLBACK_MODEL",
            "ASTRA_OMNI_IMAGE_FALLBACK_FREE_CONFIRMED",
            "ASTRA_OMNI_IMAGE_FALLBACK_API_KEY",
        )
        for name in names:
            with self.subTest(name=name):
                self.assertIn(f"{name} ||", workflow)
                self.assertIn(f"{name}2", workflow)

    def test_preload_openrouter_requires_explicit_free_plan_confirmation(self):
        workflow = Path(".github/workflows/astra-v2-preload.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            "matrix.lane == 0 && vars.ASTRA_OPENROUTER_FREE_CONFIRMED == '1' && '1' || '0'",
            workflow,
        )
        self.assertNotIn(
            "ASTRA_OPENROUTER_ENABLED: ${{ matrix.lane == 0 && '1' || '0' }}",
            workflow,
        )

    def test_paid_provider_path_remains_disabled(self):
        workflow = Path(".github/workflows/astra-story-factory.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("ASTRA_OMNI_IMAGE_ALLOW_PAID: '0'", workflow)


if __name__ == "__main__":
    unittest.main()
