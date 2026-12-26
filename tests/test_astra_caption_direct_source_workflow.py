from pathlib import Path
import unittest


class CaptionDirectSourceWorkflowTests(unittest.TestCase):
    def test_source_collection_is_optional_and_non_blocking(self):
        workflow = Path(".github/workflows/astra-parallel-caption-batch.yml").read_text(encoding="utf-8")
        step = workflow.split("- name: Collect optional source context", 1)[1]
        step = step.split("\n      - name:", 1)[0]
        self.assertIn("continue-on-error: true", step)
        self.assertIn("python -m astra_v2.trend_source_collector", step)
        self.assertIn("Optional source collection unavailable; continuing without sources.", step)
        self.assertNotIn("No direct publisher evidence; factual lane must not render", step)
        self.assertNotIn("ASTRA_DIRECT_PUBLISHER_SOURCES=", step)

    def test_optional_sources_are_passed_only_when_collected(self):
        workflow = Path(".github/workflows/astra-parallel-caption-batch.yml").read_text(encoding="utf-8")
        generation = workflow.split("- name: Generate original Short on this runner", 1)[1]
        generation = generation.split("\n      - name:", 1)[0]
        self.assertIn('if [[ -f "output/${{ matrix.lane }}/research-sources.json" ]]; then', generation)
        self.assertIn('args+=(--sources-file "output/${{ matrix.lane }}/research-sources.json")', generation)


if __name__ == "__main__":
    unittest.main()
