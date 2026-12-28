# ASTRA nine-lane caption release operations

## Generation schedule and lanes

The `ASTRA Parallel Caption Shorts Batch` workflow is configured to run eight
times daily at minute 17 every three hours (`17 */3 * * *`). Each workflow run
fans out across all nine lanes in parallel and aggregates the available review
packages into one batch report:

1. `brain_puzzle`
2. `science_explained`
3. `india_gk`
4. `money_business`
5. `mystery`
6. `geography_gk`
7. `psychology`
8. `what_if`
9. `trending_topics`

A cron entry is a requested trigger cadence, not a guarantee that a batch
starts exactly on time. GitHub may delay or coalesce scheduled runs, and
individual lane jobs can fail independently. Verify actual `schedule` events,
all nine lane job results, and the aggregate report on the current main revision
before claiming that the batch is operating reliably.

The workflow prepares shared model/runtime caches and renders all nine lanes
per batch. This is not video preloading and does not create a publication queue.
The caption batch workflow does not receive YouTube OAuth credentials and
does not upload videos.

## Release and publication boundary

Each Short must independently pass editorial, independent, audiovisual QA,
production, platform preflight, duplicate, quota, and spacing checks. Each
candidate needs its own signed release and one-time publication authorization.
A signature or authorization for one candidate must never be reused for another.

The dedicated `ASTRA Caption Release Bundle - Verify and Seal` workflow is
manually dispatched. It accepts one complete signed candidate bundle, verifies
the source run and trusted signatures, checks the durable state snapshot, and
emits one immutable artifact named
`astra-caption-release-bundle-<run-id>`.

A successful sealed bundle can trigger the existing one-item publisher through `ASTRA Caption Release Publish Coordinator`. The coordinator runs after the release-bundle workflow, verifies the successful `main`-branch producer and its exact release/publish-intent artifacts, and dispatches one publisher run only when `publish_after_release` is true (the release workflow input defaults to true). The coordinator does not itself upload; the one-item publisher still performs all signature, fresh-state, channel, duplicate, quota, spacing, one-time authorization, and protected-environment checks.

This is an automatic **single-item handoff**, not a serial multi-item queue. The nine-lane dry-run workflow in the serial-publishing prototype only checks nine sealed run/artifact identities; it does not dispatch publishers. A state-aware serial coordinator that prepares fresh evidence and advances to the next candidate only after confirmed publication and durable reconciliation is not implemented. Do not pre-seal nine candidates against one state snapshot: each later candidate's preflight and platform receipt must be fresh after the previous candidate changes durable state.

The one-item publisher rechecks source workflow identity, exact artifact name,
signatures, fresh state, channel identity, recent-upload duplicates, and
one-time authorization. It makes at most one upload attempt and reconciles only
a confirmed public, processed upload to the durable state and duplicate
ledgers. Do not fan out nine live publisher runs concurrently. A future serial
coordinator must wait for each confirmed upload and durable reconciliation
before starting the next; an uncertain outcome must stop the queue and require
YouTube Studio readback.

## Live execution gate

Live publication is fail-closed unless
`ASTRA_CAPTION_LANE_EXECUTE=1` is explicitly configured in the
`astra-caption-publication` GitHub environment. The workflow defaults this
value to off. The repository owner must verify the environment's protection
rules and that YouTube OAuth credentials and all trusted public-key secrets
are correctly configured there. Workflow source alone does not establish
those settings or prove that live publication is enabled. Do not put
credentials or private signing keys in the repository.

## Independent scene-coverage attestation

The caption sidecar's scene mapping is deterministic evidence, not an
independent review. The signed audiovisual QA registry must also include
`scene_coverage_complete: true` and a `scene_count` matching the number of
spoken source scenes. Production-integration QA combines both checks; missing
or mismatched attestation remains a blocker in the publisher projection. The
queue preview, queue-write preview, release authorization, final publish
authorization, and one-shot upload boundary each recheck the attestation and
matching scene count. A downstream preview cannot restore a missing upstream
attestation.

This field proves source-scene text mapping only. It does not claim forced
audio alignment or prove that estimated caption timestamps match every spoken
word. Scene mapping and independent QA do not grant production approval,
publisher eligibility, queue admission, or upload authorization.

## Throughput limits

The generation workflow requests one complete nine-lane review batch every
three hours. It does not promise exact start times or successful completion of
every lane; individual job results and the aggregate report are authoritative.
Release sealing and publishing are separate gated steps, and
the publisher currently handles one individually authorized upload per
dispatch. The legacy publisher's five-minute minimum upload interval also
limits that path to at most 12 uploads per hour. Do not advertise the target of
nine uploads every five minutes as supported by the current architecture.

## CI contract coverage

`tests/test_caption_publisher_workflow_contract.py` checks the nine-lane
schedule, release-bundle trigger identity, protected execution switch, and
single-upload retry prohibition.
