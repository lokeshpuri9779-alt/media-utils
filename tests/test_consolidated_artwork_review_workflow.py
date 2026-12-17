from pathlib import Path
import unittest


class ConsolidatedArtworkReviewWorkflowTests(unittest.TestCase):
    def test_workflow_is_manual_and_downloads_all_nine_lanes(self):
        workflow = Path(
            ".github/workflows/astra-consolidated-artwork-review-queue.yml"
        ).read_text()
        self.assertIn("workflow_dispatch:", workflow)
        for lane in range(9):
            self.assertIn(
                f"astra-artwork-gaps-${{{{ inputs.source_preload_run_id }}}}-{lane}",
                workflow,
            )
        self.assertIn("--require-all-lanes", workflow)
        self.assertIn("--review-packets-dir reports/artwork-gap-review-packets", workflow)
        self.assertIn("out/consolidated-artwork-review-packet.json", workflow)
        self.assertIn("astra_v2/artwork_remediation_queue.py", workflow)
        self.assertIn("out/artwork-remediation-queue.json", workflow)
        self.assertIn("actions/upload-artifact@v4", workflow)
        self.assertIn("Create audit manifest and checksums", workflow)
        self.assertIn("artwork-review-audit-manifest.json", workflow)
        self.assertIn("\"sha256\"", workflow)
        self.assertIn("review_workflow_run_id", workflow)

    def test_workflow_has_no_provider_or_publisher_action(self):
        workflow = Path(
            ".github/workflows/astra-consolidated-artwork-review-queue.yml"
        ).read_text().lower()
        self.assertNotIn("omni_image", workflow)
        self.assertNotIn("image_generation", workflow)
        self.assertNotIn("youtube", workflow)
        self.assertNotIn("publish", workflow)
        self.assertNotIn("artwork_remediation_queue.py --generate", workflow)


if __name__ == "__main__":
    unittest.main()
