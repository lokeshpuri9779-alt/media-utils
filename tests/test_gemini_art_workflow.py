import unittest
from pathlib import Path


class GeminiArtWorkflowContract(unittest.TestCase):
    def test_workflow_uses_real_approved_intake_and_history(self):
        text = Path(".github/workflows/astra-gemini-art-staging.yml").read_text()
        self.assertIn("editorial/reviewed_stories.json", text)
        self.assertIn("editorial/reviewed_decisions.json", text)
        self.assertIn("git fetch origin astra-state", text)
        self.assertIn('test -s astra_v2_state.json', text)
        self.assertIn('test -s astra_story_history.json', text)
        self.assertIn("astra-pending-art-", text)
        self.assertNotIn("schedule:", text)
        self.assertIn("confirm_api_usage:", text)
        self.assertIn("default: false", text)
        self.assertIn("type: boolean", text)
        self.assertIn("if: inputs.confirm_api_usage == true && vars.ASTRA_GEMINI_FREE_CONFIRMED == '1'", text)
        self.assertIn("ASTRA_GEMINI_FREE_CONFIRMED: ${{ vars.ASTRA_GEMINI_FREE_CONFIRMED || '0' }}", text)


    def test_manual_gemini_workflows_require_free_plan_confirmation(self):
        for path in (
            ".github/workflows/astra-caption-short-review-generation.yml",
            ".github/workflows/astra-caption-short-generate-render.yml",
        ):
            text = Path(path).read_text()
            self.assertIn("confirm_api_usage:", text)
            self.assertIn("default: false", text)
            self.assertIn("vars.ASTRA_GEMINI_FREE_CONFIRMED == '1'", text)
            self.assertIn("ASTRA_GEMINI_FREE_CONFIRMED: ${{ vars.ASTRA_GEMINI_FREE_CONFIRMED || '0' }}", text)

    def test_gemini_batch_and_story_factory_are_free_tier_gated(self):
        batch = Path(".github/workflows/astra-gemini-proposal-batch.yml").read_text()
        self.assertIn("inputs.confirm_api_usage == true && vars.ASTRA_GEMINI_FREE_CONFIRMED == '1'", batch)
        factory = Path(".github/workflows/astra-story-factory.yml").read_text()
        self.assertIn("vars.ASTRA_GEMINI_FREE_CONFIRMED == '1'", factory)
        self.assertIn("ASTRA_GEMINI_FREE_CONFIRMED: ${{ vars.ASTRA_GEMINI_FREE_CONFIRMED || '0' }}", factory)


if __name__ == "__main__":
    unittest.main()
