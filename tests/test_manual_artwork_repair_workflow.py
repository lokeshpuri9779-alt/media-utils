"""Static safety contract for the manual review-only artwork workflow."""
from pathlib import Path
import unittest


class ManualArtworkWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = Path(".github/workflows/astra-manual-artwork-repair.yml").read_text()

    def test_manual_dispatch_only_and_free_confirmation_defaults_off(self):
        self.assertIn("workflow_dispatch:", self.workflow)
        self.assertNotIn("\n  push:", self.workflow)
        self.assertIn("default: 'no'", self.workflow)
        self.assertIn("inputs.free_tier_confirmed == 'yes'", self.workflow)

    def test_paid_routes_and_publication_remain_disabled(self):
        self.assertIn("ASTRA_OMNI_IMAGE_ALLOW_PAID: '0'", self.workflow)
        self.assertIn("ASTRA_OMNI_IMAGE_FALLBACK_ENDPOINT: ''", self.workflow)
        self.assertIn("Automatic approval: **disabled**", self.workflow)
        self.assertIn("Publication approval: **disabled**", self.workflow)
        self.assertIn("Publishing triggered: **no**", self.workflow)

    def test_cli_matches_image_preproduction_module(self):
        self.assertIn("--queue repair-queue.json", self.workflow)
        self.assertIn("--root artwork-review-assets", self.workflow)
        self.assertIn("--manifest artwork-review-assets/preproduction.json", self.workflow)
        self.assertIn("--limit", self.workflow)

    def test_artifact_is_review_only_and_retained(self):
        self.assertIn("astra-review-only-artwork-", self.workflow)
        self.assertIn("retention-days: 14", self.workflow)

    def test_unconfirmed_path_is_provider_free_queue_preview(self):
        self.assertIn("queue-only-preview:", self.workflow)
        self.assertIn("inputs.free_tier_confirmed != 'yes'", self.workflow)
        self.assertIn("astra-artwork-queue-preview-", self.workflow)
        self.assertIn('Image provider calls: **0**', self.workflow)


if __name__ == "__main__":
    unittest.main()
