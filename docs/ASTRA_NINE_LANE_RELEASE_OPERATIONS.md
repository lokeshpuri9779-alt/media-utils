# ASTRA nine-lane caption release operations

## Daily generation

The scheduled `ASTRA Parallel Caption Shorts Batch` workflow is triggered every
15 minutes: one topic per 15-minute trigger. Each run selects one lane and
generates one review package; the nine lanes rotate across successive runs.
A 15-minute trigger is not a guarantee that a Short completes every 15 minutes.
Generation time, runner availability, and GitHub Actions scheduling can delay
or coalesce runs.

1. `brain_puzzle`
2. `science_explained`
3. `india_gk`
4. `money_business`
5. `mystery`
6. `geography_gk`
7. `psychology`
8. `what_if`
9. `trending_topics`

Generation is not publication. The batch workflow does not receive YouTube
OAuth credentials and does not upload videos.

## Release and publication boundary

Each Short must independently pass editorial, independent, audiovisual QA,
production, platform preflight, duplicate, quota, and spacing checks. Each
candidate needs its own signed release and one-time publication authorization.
A signature or authorization for one candidate must never be reused for another.

The dedicated `ASTRA Caption Release Bundle - Verify and Seal` workflow accepts
one complete signed candidate bundle, verifies the source run and trusted
signatures, checks the durable state snapshot, and emits one immutable artifact
named `astra-caption-release-bundle-<run-id>`.

A successful sealed bundle does **not** trigger publication. The release-bundle
workflow is manually dispatched and emits an immutable verification artifact.
The nine-lane coordinator is also a manual, dry-run validation workflow: it
checks source-run identity, artifacts, signatures and state snapshots, but does
not load YouTube credentials, dispatch the publisher, or upload.

The separate one-item caption publisher is manually dispatched. Its live mode
is fail-closed behind the intended protected execution environment and
existing publication gates. The environment's protection rules and required
configuration must be independently verified by a repository owner; this
document does not assert that those settings are already in place. It rechecks
source workflow identity, exact artifact name, signatures, fresh state, channel
identity, recent-upload duplicates, and one-time authorization. It makes at
most one upload attempt and reconciles only a confirmed public, processed
upload to the durable state and duplicate ledgers. A future serial coordinator
must be implemented and tested before describing a sealed bundle as an
automatic publication trigger.

## Live execution gate

Automatic publication is intentionally blocked unless
`ASTRA_CAPTION_LANE_EXECUTE=1` is explicitly configured in the intended
`astra-caption-publication` GitHub environment. The default is off. The
repository owner must verify that this environment has the required protection
rules and that YouTube OAuth credentials and all trusted public-key secrets
are correctly configured there. Current branch protection is not established
by this workflow documentation. Do not put credentials or private signing
keys in the repository.

## Nine-lane operating rule

The current release and publisher path handles **one approved Short per sealed
release bundle**, with manual publisher dispatch. The dry-run coordinator can
validate nine independent bundles but cannot publish them.
Do not treat the generation matrix as nine publication approvals, and do not
reuse one candidate's authorization for the other eight.

Do not fan out nine live publisher runs concurrently. Keep the existing
single-upload attempt, durable-state freshness, quota, spacing, and duplicate
protections intact. A serial nine-item coordinator must wait for each confirmed
upload and durable reconciliation before starting the next item; an uncertain
upload outcome stops the queue and requires YouTube Studio readback.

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

## Actual batch execution limits

The generation workflow uses a 15-minute cron trigger and selects exactly one
lane per run after its shared cache-preparation job. It rotates through the nine
lanes using the GitHub run number. This is trigger cadence, not a throughput
promise: a lane can take longer than 15 minutes, and GitHub scheduled runs may
be delayed or coalesced. The aggregator may update shared originality history
after a lane completes. It does not publish. Main-branch pushes must never wake
the production publisher; only the five-minute scheduled queue-check event
may do so.

## CI contract coverage

`tests/test_caption_publisher_workflow_contract.py` checks the nine-lane
schedule, release-bundle trigger identity, protected execution switch, and
single-upload retry prohibition.
