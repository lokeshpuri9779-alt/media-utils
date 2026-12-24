from pathlib import Path
import unittest


class CaptionDirectSourceWorkflowTests(unittest.TestCase):
    def test_direct_source_check_uses_shell_safe_inline_python(self):
        workflow = Path(".github/workflows/astra-parallel-caption-batch.yml").read_text(encoding="utf-8")
        step = workflow.split("- name: Collect required direct-publisher evidence for factual lanes", 1)[1]
        step = step.split("\n      - name:", 1)[0]
        self.assertIn("ASTRA_LANE=\"$lane\" python -c", step)
        self.assertIn("ASTRA_DIRECT_PUBLISHER_SOURCES=", step)
        self.assertNotIn("python - <<'PY'", step)


if __name__ == "__main__":
    unittest.main()
