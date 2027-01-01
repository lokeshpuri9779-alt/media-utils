# ASTRA nine-lane caption release operations

## Generation schedule and lanes

The `ASTRA Parallel Caption Shorts Batch` workflow is configured for 3 scheduled batch starts per day (07:00/13:00/16:00 IST; cron `30 1`, `30 7`, `30 10` UTC), owner decision 2027-01-01 replacing the former 90-starts/day equal nine-lane fan-out. Each run renders a 3-lane slice of the evidence-weighted planned rotation (`astra_v2/nine_lane_planner.py matrix`), 9 review packages/day, then aggregates them into one batch report judged against the planned lanes. Active lanes: `brain_puzzle`, `science_explained`, `india_gk`, `mystery`, `geography_gk`, `psychology`, `what_if`. `money_business` and `trending_topics` are retired from rotation (code dormant, planner cap 0).

A cron entry is a requested trigger cadence, not a guarantee that a batch starts exactly on time. GitHub may delay or coalesce scheduled runs, and individual lane jobs can fail independently. Verify actual `schedule` events, planned lane job results, and the aggregate report on the current main revision before claiming that the batch is operating reliably.

The workflow prepares shared model/runtime caches and renders the planned lanes per batch; per-lane concurrency groups serialize runs for the same lane. Ranked review packages may be queued toward the publisher by the supply bridge (`astra_v2/nine_lane_supply_bridge.py`) only after media-QA, originality and copyright-attestation gates pass; the bridge queues for signed authorisation and never approves or publishes. The caption batch workflow does not receive YouTube OAuth credentials and does not upload videos.

## Release and publication boundary

Each Short must independently pass editorial, independent, audiovisual QA, production, platform preflight, duplicate, quota, and spacing checks. Each candidate needs its own signed release and one-time publication authorization. A signature or authorization for one candidate must never be reused for another.

The dedicated `ASTRA Caption Release Bundle - Verify and Seal` workflow is manually dispatched. It accepts one complete signed candidate bundle, verifies the source run and trusted signatures, checks the durable state snapshot, and emits one immutable artifact named `astra-caption-release-bundle-<run-id>`.

A successful sealed bundle does **not** trigger publication. The separate one-item caption publisher is also manually dispatched. The nine-lane coordinator is a manual, dry-run validation workflow: it checks source-run identity, artifacts, signatures and state snapshots, but does not load YouTube credentials, dispatch the publisher, or upload. A serial coordinator that automatically advances signed bundles through publication is not implemented.

The one-item publisher rechecks source workflow identity, exact artifact name, signatures, fresh state, channel identity, recent-upload duplicates, and one-time authorization. It makes at most one upload attempt and reconciles only a confirmed public, processed upload to the durable state and duplicate ledgers. Do not fan out nine live publisher runs concurrently. A future serial coordinator must wait for each confirmed upload and durable reconciliation before starting the next; an uncertain outcome must stop the queue and require YouTube Studio readback.

## Live execution gate

Live publication is fail-closed unless `ASTRA_CAPTION_LANE_EXECUTE=1` is explicitly configured in the `astra-caption-publication` GitHub environment. The workflow defaults this value to off. The repository owner must verify the environment's protection rules and that YouTube OAuth credentials and all trusted public-key secrets are correctly configured there. Workflow source alone does not establish those settings or prove that live publication is enabled. Do not put credentials or private signing keys in the repository.

## Independent scene-coverage attestation

The caption sidecar's scene mapping is deterministic evidence, not an independent review. The signed audiovisual QA registry must also include `scene_coverage_complete: true` and a `scene_count` matching the number of spoken source scenes. Production-integration QA combines both checks; missing or mismatched attestation remains a blocker in the publisher projection. The queue preview, queue-write preview, release authorization, final publish authorization, and one-shot upload boundary each recheck the attestation and matching scene count. A downstream preview cannot restore a missing upstream attestation.

This field proves source-scene text mapping only. It does not claim forced audio alignment or prove that estimated caption timestamps match every spoken word. Scene mapping and independent QA do not grant production approval, publisher eligibility, queue admission, or upload authorization.

## Throughput limits

The generation workflow requests three planned-rotation review batches per day (9 packages/day). It does not promise exact start times or successful completion of every lane; individual job results and the aggregate report are authoritative. Release sealing and publishing are separate gated steps, and the publisher currently handles one individually authorized upload per dispatch. The legacy publisher's five-minute minimum upload interval also limits that path to at most 12 uploads per hour. Do not advertise the target of nine uploads every five minutes as supported by the current architecture.

## CI contract coverage

`tests/test_caption_publisher_workflow_contract.py` checks the planned-rotation schedule, release-bundle trigger identity, protected execution switch, and single-upload retry prohibition.
