from pathlib import Path
import unittest


class StudioFullPreviewWorkflowTests(unittest.TestCase):
    def test_missing_pinned_asset_pack_skips_only_visual_preview_steps(self):
        workflow = Path(".github/workflows/studio-full-preview-qa.yml").read_text(encoding="utf-8")
        restore = workflow.split(
            "- name: Restore verified existing visual asset pack", 1
        )[1].split("- name: Report full Studio preview skipped", 1)[0]
        self.assertIn("id: restore_pack", restore)
        self.assertIn("continue-on-error: true", restore)
        self.assertIn("steps.restore_pack.outcome != 'success'", workflow)

        visual_steps = (
            "Validate local visual assets before Studio preview",
            "Verify pending production assets are rejected and prepare isolated QA fixtures",
            "Render real Studio narration preview (no YouTube upload)",
            "Require confirmed asset-pack use in narrated render",
            "Verify completed MP4 and audio",
        )
        for name in visual_steps:
            step = workflow.split(f"- name: {name}", 1)[1].split("- name:", 1)[0]
            self.assertIn("if: steps.restore_pack.outcome == 'success'", step)

        pose_review = workflow.split(
            "- name: Review character pose repetition (diagnostic only)", 1
        )[1].split("- name:", 1)[0]
        self.assertIn("steps.restore_pack.outcome == 'success'", pose_review)
        self.assertIn("Source and narration tests still run.", workflow)


if __name__ == "__main__":
    unittest.main()
