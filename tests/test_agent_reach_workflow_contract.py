from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/agent-reach-isolated-evaluation.yml"


class AgentReachWorkflowContractTests(unittest.TestCase):
    def test_is_pinned_read_only_and_secret_free(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("af15a76c4a1debb6246e5d99cef1af0535bd56e3", text)
        self.assertIn("contents: read", text)
        self.assertIn("persist-credentials: false", text)
        self.assertIn("MIT licence", text)
        self.assertIn("-c constraints.txt", text)
        self.assertNotIn("secrets.", text)
        self.assertNotIn("YOUTUBE", text.upper())
        self.assertNotIn("agent-reach setup", text)
        self.assertNotIn("agent-reach login", text)
        self.assertNotIn("cookies", text.lower())

    def test_discovery_is_public_read_only_and_no_key(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("github search", text)
        self.assertIn("--backend github-api", text)
        self.assertIn("GH_TOKEN: ''", text)
        self.assertIn("GITHUB_TOKEN: ''", text)
        self.assertIn("test_public_first.py", text)
        self.assertIn("test_url_security.py", text)
        self.assertNotIn("agent-reach add", text)
        self.assertNotIn("agent-reach configure", text)


if __name__ == "__main__":
    unittest.main()
