from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/astra-caption-nine-lane-independent-review.yml").read_text()


class CaptionNineLaneIndependentReviewWorkflowTests(unittest.TestCase):
    def test_manual_handoff_is_scoped_to_the_nine_known_lanes(self):
        self.assertIn("workflow_dispatch:", WORKFLOW)
        self.assertIn(".github/workflows/astra-parallel-caption-batch.yml", WORKFLOW)
        for lane in (
            "brain_puzzle", "science_explained", "india_gk",
            "money_business", "mystery", "geography_gk",
            "psychology", "what_if", "trending_topics",
        ):
            self.assertIn("- " + lane, WORKFLOW)
            self.assertIn("astra-short-${REVIEW_LANE}-${SOURCE_RUN_ID}", WORKFLOW)

    def test_review_receipt_is_cryptographically_verified_against_exact_media(self):
        self.assertIn("verify_review_bundle(root, os.environ[\"ASTRA_CAPTION_INDEPENDENT_PUBLIC_KEY\"])", WORKFLOW)
        self.assertIn("review-decision.json", WORKFLOW)
        self.assertIn("rayvan-short.mp4", WORKFLOW)
        self.assertIn("rayvan-short.captions.json", WORKFLOW)
        self.assertIn("candidate.get(\"content_type\") != os.environ[\"REVIEW_LANE\"]", WORKFLOW)

    def test_handoff_stops_at_editorial_review_without_production_or_publication(self):
        self.assertIn("build_production_review_packet", WORKFLOW)
        self.assertIn('"editorial_review_pending": True', WORKFLOW)
        self.assertIn('"production_approval": False', WORKFLOW)
        self.assertIn('"publisher_eligible": False', WORKFLOW)
        self.assertIn('"published": False', WORKFLOW)

    def test_workflow_has_no_upload_credentials_or_write_authority(self):
        self.assertIn("permissions:\n  actions: read\n  contents: read", WORKFLOW)
        self.assertNotIn("contents: write", WORKFLOW)
        self.assertNotIn("actions: write", WORKFLOW)
        self.assertNotIn("YOUTUBE_REFRESH_TOKEN", WORKFLOW)
        self.assertNotIn("YOUTUBE_CLIENT_SECRET", WORKFLOW)
        self.assertNotIn("--execute", WORKFLOW)
        self.assertNotIn("workflow_run:", WORKFLOW)
        self.assertNotIn("PRIVATE_KEY", WORKFLOW)


if __name__ == "__main__":
    unittest.main()
