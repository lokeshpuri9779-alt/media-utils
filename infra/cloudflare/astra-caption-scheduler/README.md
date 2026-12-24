# ASTRA caption scheduler (Cloudflare Worker)

This is an external, free-tier cron fallback for GitHub's unreliable scheduled events. It dispatches only the existing caption-generation workflow. It does not preload story/video assets, approve candidates, create release signatures, or publish to YouTube.

## Deploy

The repository includes a manual GitHub Actions deployment workflow.

1. Create a Cloudflare API token with Workers Scripts **Edit** permission for the account.
2. Create a GitHub fine-grained token scoped only to lokeshpuri9779-alt/media-utils, with **Actions: Read and write**.
3. Add these repository Actions secrets (Settings → Secrets and variables → Actions):
   - CLOUDFLARE_API_TOKEN
   - CLOUDFLARE_ACCOUNT_ID
   - ASTRA_GITHUB_TOKEN (the fine-grained GitHub token from step 2)
4. Open Actions → **ASTRA Cloudflare Scheduler Deploy** → Run workflow.

The deployment workflow publishes the Worker, then transfers ASTRA_GITHUB_TOKEN into the Cloudflare Worker secret GITHUB_TOKEN. No token is stored in the repository or printed in logs.

5. Confirm the Cron Trigger */5 * * * * is visible in Cloudflare Worker settings and inspect Worker logs. The public /health endpoint reports only service status.

## Behaviour

- Runs every five minutes, independently of GitHub Actions scheduled events.
- Checks the target workflow's main-branch runs before dispatching.
- Does nothing if a production run is queued or active.
- Waits at least 12 minutes after the latest production activity before recovery.
- Applies a 15-minute retry delay after a failed run and a 15-minute cooldown after a recovery dispatch.
- Dispatches one run of astra-parallel-caption-batch.yml on main.

## Important limits

This is a recovery trigger, not a throughput upgrade. The pipeline still generates one lane per run and each candidate requires independent editorial approval and signed release authorization. GitHub runner availability, model runtime, and publication controls still apply. It does not guarantee nine Shorts every five minutes.
