# ASTRA caption scheduler (Cloudflare Worker)

This is an external, free-tier cron fallback for GitHub's unreliable scheduled events. It dispatches only the existing caption-generation workflow. It does not preload story/video assets, approve candidates, create release signatures, or publish to YouTube.

## Deploy without an always-on PC

The repository includes a GitHub Actions deployment workflow. Add these **repository secrets** in GitHub Settings → Secrets and variables → Actions:

- \`CLOUDFLARE_API_TOKEN\`: Cloudflare API token with permission to edit Workers Scripts for the target account.
- \`CLOUDFLARE_ACCOUNT_ID\`: Cloudflare account ID.
- \`ASTRA_SCHEDULER_GITHUB_TOKEN\`: GitHub fine-grained token scoped only to \`lokeshpuri9779-alt/media-utils\`, with **Actions: Read and write**. The deploy workflow installs it as the Worker secret \`GITHUB_TOKEN\`.

Never commit any of these tokens. The deployment workflow is **manual-only**. After the secrets are configured, open GitHub Actions → `Deploy ASTRA Cloudflare Caption Scheduler` → **Run workflow**, select `main`, and start the deployment. The workflow deploys the Worker and installs its GitHub token secret. It does not deploy automatically on pushes or pull-request merges.

Confirm the Cron Trigger \`*/5 * * * *\` is visible in Cloudflare Worker settings and inspect Worker logs. If the deployment workflow reports missing secrets, add them and rerun it.

## Behaviour

- Runs every five minutes, independently of GitHub Actions scheduled events.
- Checks the target workflow's main-branch runs before dispatching.
- Does nothing if a production run is queued or active.
- Waits at least 12 minutes after the latest production activity before recovery.
- Applies a 15-minute retry delay after a failed run and a 15-minute cooldown after a recovery dispatch.
- Dispatches one run of astra-parallel-caption-batch.yml on main.

## Important limits

This is a recovery trigger, not a throughput upgrade. The pipeline still generates one lane per run and each candidate requires independent editorial approval and signed release authorization. GitHub runner availability, model runtime, and publication controls still apply. It does not guarantee nine Shorts every five minutes.
