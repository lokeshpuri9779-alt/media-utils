"""Publisher must retain renderer-rejected scenes as review-only artifacts."""
import unittest
from pathlib import Path


class PublisherArtworkGapHandoffTests(unittest.TestCase):
    def test_publisher_persists_and_archives_review_only_gap_packets(self):
        workflow = Path(".github/workflows/astra-v2-publish.yml").read_text()
        self.assertIn("ASTRA_ARTWORK_GAP_REPORT: '1'", workflow)
        self.assertIn("runtime-health/artwork-gap-reports/lane-0.json", workflow)
        self.assertIn("python -m astra_v2.artwork_gap_review_packet", workflow)
        self.assertIn("astra-publisher-artwork-review-", workflow)
        self.assertIn("runtime-health/artwork-gap-review-packets/", workflow)
        self.assertIn("publication_approval", Path(
            "astra_v2/artwork_gap_review_packet.py").read_text())
        # Diagnostic packet creation must never become a publish trigger.
        self.assertNotIn("workflow_dispatch:", workflow.split(
            "- name: Build human-reviewable artwork repair packet", 1)[1].split(
            "- name: Persist verified character episode", 1)[0])


if __name__ == "__main__":
    unittest.main()
