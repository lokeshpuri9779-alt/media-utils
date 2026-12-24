from pathlib import Path
import unittest


class AstraCloudflareSchedulerDeployWorkflowTests(unittest.TestCase):
    def test_deploy_runs_only_from_main_push_or_manual_dispatch(self):
        workflow = Path(
            ".github/workflows/deploy-astra-cloudflare-caption-scheduler.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("push:", workflow)
        self.assertIn("branches: [main]", workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("pull_request:", workflow)

    def test_deploy_uses_repository_secrets_and_sets_worker_github_token(self):
        workflow = Path(
            ".github/workflows/deploy-astra-cloudflare-caption-scheduler.yml"
        ).read_text(encoding="utf-8")
        for secret in (
            "secrets.CLOUDFLARE_API_TOKEN",
            "secrets.CLOUDFLARE_ACCOUNT_ID",
            "secrets.ASTRA_SCHEDULER_GITHUB_TOKEN",
        ):
            self.assertIn(secret, workflow)
        self.assertIn("wrangler@4 deploy", workflow)
        self.assertIn("wrangler@4 secret put GITHUB_TOKEN", workflow)
        self.assertIn("printf '%s' \"$ASTRA_SCHEDULER_GITHUB_TOKEN\"", workflow)
        self.assertNotIn("echo \"$ASTRA_SCHEDULER_GITHUB_TOKEN\"", workflow)


if __name__ == "__main__":
    unittest.main()
