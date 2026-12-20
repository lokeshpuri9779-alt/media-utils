# ASTRA Caption History PR Cutover Plan

## Current state

The nine-lane caption batch workflow still writes originality history directly to `main` in its `aggregate-history` job. The PR proposal workflow is an isolated, manual-only path and is not a replacement for that writer.

The proposal path currently:
- accepts only a completed successful nine-lane batch from this repository's `main` branch;
- requires the source run commit to still equal the current `main` tip;
- downloads the exact lane artifacts and reconstructs the append-only history proposal;
- validates proposal schema, content digest, base-history digest, JSONL fingerprints, record counts, lane identity, and deterministic branch identity;
- defaults `create_pr` to false;
- if explicitly enabled, creates a review-only branch and pull request, with no auto-merge or publication operation.

The artifact validator is covered by direct positive and adversarial unit tests. The proposal test workflow runs on changes to the proposal modules and tests.

## Security limitations — do not treat as production-ready

1. The workflow's `GITHUB_REF == refs/heads/main` check is an operational guard, not a trusted-workflow boundary. The workflow definition is loaded from the selected ref before its steps execute.
2. The repository's `main` and `astra-caption-journal` branches were last observed unprotected. Current GitHub credentials could not configure branch protection or rulesets.
3. The daily batch writer still has `contents: write` and pushes history directly to `main`. A PR proposal path does not make the current writer PR-gated.
4. The proposal workflow has not been dispatched with `create_pr=true`; no history PR has been created or merged.

Do not describe the system as protected by mandatory review until the repository owner has configured and independently verified the required policy.

## Required cutover sequence

### Gate 1 — establish repository governance
- An owner/admin configures branch protection or a ruleset for `main` and the history PR target.
- Require pull requests and at least one approving review; dismiss stale approvals.
- Require strict status checks, including `caption-contracts`.
- Disable force pushes and branch deletion.
- Verify the effective policy through GitHub's API and a negative test. A workflow-level check alone is not sufficient.

### Gate 2 — establish a trusted privileged workflow
- Move privileged PR creation into a trusted workflow source that contributors cannot alter through the dispatch ref.
- Keep proposal preparation read-only.
- Keep write permissions confined to the smallest possible PR-creation job.
- Validate the artifact again inside the privileged boundary, bind it to the exact source run and base commit, and allow changes only to `data/story_history.jsonl`.
- Do not grant publication, YouTube, or deployment permissions to this workflow.

### Gate 3 — prove the proposal path without creating a PR
- Run the proposal workflow with `create_pr=false` against a real, completed batch.
- Inspect the evidence artifact and compare its proposed JSONL against the source batch artifacts and exact base commit.
- Confirm no branch, commit, PR, state mutation, or upload was created.

### Gate 4 — explicit review-only PR trial
- Only after Gates 1–3 pass, obtain owner approval to run with `create_pr=true`.
- Inspect the complete diff and workflow receipts.
- Do not auto-merge. Require independent human review and required CI.

### Gate 5 — controlled daily-writer cutover
- Only after the PR trial is accepted, change the scheduled daily batch to stop pushing history directly to `main`.
- Preserve the nine-lane review artifact and batch report, and make history proposal generation consume those immutable run artifacts.
- Ensure a failed or incomplete batch adds no history and never creates a PR.
- Add concurrency and stale-base handling so two batches cannot silently overwrite or reorder history.
- Verify the new daily flow end-to-end before removing the legacy direct-write path.

## Current operating rule

Until the gates above are complete, leave the daily writer and proposal workflow architecture unchanged. Keep the proposal workflow manual, keep `create_pr=false` by default, and do not dispatch generation or publication workflows as part of validation.
