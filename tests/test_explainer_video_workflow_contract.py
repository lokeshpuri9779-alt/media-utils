from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/explainer-video-isolated-evaluation.yml"


class ExplainerVideoWorkflowContractTests(unittest.TestCase):
    def test_is_pinned_read_only_and_secret_free(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("59c67820c7d50dedc981f2fb9fe688d1c129d707", text)
        self.assertIn("contents: read", text)
        self.assertIn("persist-credentials: false", text)
        self.assertIn("npm ci --ignore-scripts", text)
        self.assertIn("node --test core/tests/repo-ingest.test.mjs", text)
        self.assertNotIn("npm test", text)
        self.assertIn("--silent", text)
        self.assertNotIn("secrets.", text)
        self.assertNotIn("OPENSPEAKER_API_KEY", text)
        self.assertNotIn("YOUTUBE", text.upper())
        self.assertNotIn("workflow_run:", text)

    def test_renderer_and_style_are_explicitly_review_only(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("local-vs-cloud-stack", text)
        self.assertIn("--aspect 9:16", text)
        self.assertIn("readcheck.mjs", text)
        self.assertIn("ffprobe", text)
        self.assertIn("1080", text)
        self.assertIn("1920", text)
        self.assertNotIn("publish", text.lower())


if __name__ == "__main__":
    unittest.main()
