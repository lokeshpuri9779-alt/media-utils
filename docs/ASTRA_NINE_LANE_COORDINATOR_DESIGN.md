# ASTRA Nine-Lane Publishing Coordinator — Design

## Current boundary

The daily batch workflow creates nine independent review packages. Each video
still requires its own signed release authorization and a successful dedicated
release-bundle run. The existing one-video publisher is intentionally one-shot:
it consumes an attempt marker before upload, confirms YouTube reports the video
as public and processed, and then reconciles the durable state and duplicate
ledger. An uncertain outcome must never be retried automatically.

## Manifest contract added

`astra_v2.caption_lane_batch_manifest` validates a coordinator manifest with:

- Exactly the nine configured lane IDs, each appearing once.
- Nine distinct numeric source run IDs.
- Exact artifact names `astra-caption-release-bundle-{source_run_id}`.
- Explicit `execution_mode: dry_run`; any live mode is rejected.
- No signatures, approvals, tokens, upload actions, or workflow dispatch.

This is only structural validation. It does not prove a source run succeeded,
that it belongs to the dedicated release workflow, or that an artifact contains
valid signatures. The coordinator must independently verify those properties
against GitHub run metadata and run the existing full signed-bundle verifier
for every entry before any live upload.

## Required coordinator sequence

1. Validate the manifest and all nine source-run identities/artifacts.
2. Verify all nine signed bundles and confirm `candidate.json.content_type`
   matches its manifest lane; also validate the sealed queue preview and its
   `caption_only_nonfiction` publisher content lane without conflating the two.
3. In dry-run mode, report readiness without contacting YouTube upload APIs.
4. If separately authorized for live execution, process entries in deterministic
   lane order, one at a time.
5. For each entry: recheck fresh state, consume its one-time authorization,
   upload once, verify public + processed readback, then reconcile both durable
   ledgers before moving to the next entry.
6. Stop immediately on any upload ambiguity, failed readback, state race,
   reconciliation error, missing artifact, or identity mismatch. Preserve
   attempt/result evidence and require manual YouTube Studio inspection.

## Deliberately not enabled

The per-release `workflow_run` publisher trigger has now been removed. The
single-item publisher remains available only through explicit `workflow_dispatch`;
this prevents nine independent release completions from racing to publish. The
coordinator must replace this manual-only interim state only after its complete
serial validation and reconciliation path is implemented. GitHub concurrency
alone is not a FIFO queue and is not sufficient to coordinate nine workflows.

The live execution switch remains protected and off. This design change does
not create approvals, enable uploads, or publish videos.
