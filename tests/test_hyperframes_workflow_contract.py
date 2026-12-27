from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/hyperframes-isolated-evaluation.yml"


class HyperFramesWorkflowContractTests(unittest.TestCase):
    def test_is_pinned_read_only_and_secret_free(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("afa289a529646452fb9b69e71abe132c6bcf5f24", text)
        self.assertIn("contents: read", text)
        self.assertIn("persist-credentials: false", text)
        self.assertIn("hyperframes@0.10.79", text)
        self.assertIn("--ignore-scripts", text)
        self.assertNotIn("secrets.", text)
        self.assertNotIn("YOUTUBE", text.upper())
        self.assertNotIn("workflow_run:", text)

    def test_local_portrait_render_contract(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("gsap@3.14.2", text)
        self.assertIn("hyperframes browser ensure", text)
        self.assertIn("hyperframes render", text)
        self.assertIn("--fps 30", text)
        self.assertIn("--no-browser-gpu", text)
        self.assertIn("1080", text)
        self.assertIn("1920", text)
        self.assertIn("ffprobe", text)
        self.assertNotIn("npx hyperframes share", text)
        self.assertNotIn("hyperframes publish", text)


if __name__ == "__main__":
    unittest.main()
