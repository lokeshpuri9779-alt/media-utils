from pathlib import Path
import unittest


class CaptionDirectSourceWorkflowTests(unittest.TestCase):
    def test_direct_source_gate_is_delegated_to_generator_validation(self):
        workflow = Path(".github/workflows/astra-parallel-caption-batch.yml").read_text(encoding="utf-8")
        generator = Path("astra_v2/github_local_story_generator.py").read_text(encoding="utf-8")
        step = workflow.split("- name: Collect required direct-publisher evidence for factual lanes", 1)[1]
        step = step.split("\n      - name:", 1)[0]
        self.assertNotIn("python - <<'PY'", step)
        self.assertNotIn('ASTRA_LANE="$lane" python -c', step)
        self.assertIn('--sources-file "output/${{ matrix.lane }}/research-sources.json"', workflow)
        self.assertIn("factual_lane_requires_direct_publisher_source_pack", generator)


if __name__ == "__main__":
    unittest.main()
