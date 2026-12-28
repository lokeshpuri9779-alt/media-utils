# ASTRA caption-lane serial publishing: operator handoff

## Status and scope

The nine-lane serial publisher prototype is not a safe unattended batch publisher yet. The existing one-item publisher remains the live publishing path. This runbook describes the required human-controlled sequence between one confirmed upload and preparation of the next lane; it does not authorize an upload or replace any signer, observer, reviewer, or protected-environment gate.

The fixed lane order is:

1. `brain_puzzle`
2. `science_explained`
3. `india_gk`
4. `money_business`
5. `mystery`
6. `geography_gk`
7. `psychology`
8. `what_if`
9. `trending_topics`

## Why each lane must be prepared just in time

The one-item publisher consumes a one-time attempt and reconciles the result to the durable `astra-state` branch. That reconciliation advances the branch commit. A later lane's fresh-preflight report is bound to the earlier commit and must be rejected as stale. The platform observer receipt is also short-lived (55 seconds) and binds exact media and preview digests. Pre-sealing nine bundles against one state snapshot cannot safely authorize nine sequential uploads.

Never bypass the publisher's current-state comparison, reuse a consumed authorization, reuse a platform receipt, or sign against an old state commit.

## Required sequence for each lane

### 1. Finish review and production approval

Use the existing generation, full-video independent-review, editorial, QA, and production review process. The candidate must be for the exact next lane in the fixed order. Confirm that the candidate ID, MP4, captions, and projection are the same reviewed assets. A review artifact alone is not a release bundle.

### 2. Prepare a fresh local staging bundle

On the trusted local machine, stage the complete bundle required by the release-bundle workflow, including the candidate, MP4, captions, candidate projection, queue previews, signed queue/release authorization, production approval, trusted QA registry, and all required evidence. Do not edit any file after its digest has been reviewed or signed.

Fetch the latest durable state immediately before fresh preflight:

```bash
git fetch --no-tags origin astra-state
git rev-parse origin/astra-state
```

Use that exact commit and a newly fetched state snapshot for `caption_lane_fresh_preflight`. The snapshot must be no older than five minutes when the preflight is created. The preflight is read-only and does not grant publication eligibility by itself.

Before invoking the platform observer, validate this one candidate against the
latest reconciled serial journal. This local gate rejects a stale preflight
snapshot, a candidate that is not the next lane, an active/stopped prior item,
or a state commit that does not exactly match the journal's current state
anchor:

```bash
git fetch --no-tags origin astra-caption-journal
git show origin/astra-caption-journal:serial-journal.json > "$STAGING/serial-journal.json"
python -m astra_v2.caption_lane_serial_handoff \
  --journal "$STAGING/serial-journal.json" \
  --fresh-preflight "$STAGING/caption-lane-fresh-preflight.json" \
  --candidate "$STAGING/candidate.json"
```

Proceed only when the result is
`status=ready_for_separate_local_platform_observer` and its lane and
candidate ID match the staged candidate. The gate also requires the internal
admission result to be `pass`, the release authorization to remain unexpired,
the fresh preflight to leave external-platform checks to the observer, and
all queue/publish flags to remain false. This gate is read-only; it does not
create the platform receipt, sign the final publish authorization, append to
the journal, or authorize an upload. Repeat it from a newly fetched journal
and newly fetched `astra-state` snapshot for every subsequent lane.

### 3. Create fresh platform evidence

Follow `docs/CAPTION_LANE_PLATFORM_OBSERVER_RUNBOOK.md` on the trusted local machine. Use the read-only YouTube OAuth scope, confirm the current Studio daily limit and absence of pending/resumable sessions, and run the observer against this lane's exact staged bundle with both `--serial-journal` and `--serial-candidate`. The observer independently reruns the just-in-time validator against the bundle's fresh-preflight report and those exact local inputs; it signs the resulting gate digest into `platform-preflight.json`. Do not omit these arguments for nine-lane serial publishing. This prevents a separate earlier gate invocation from being swapped out before observation.

The observer private key and OAuth refresh token stay local. Do not put either in GitHub Actions secrets, release artifacts, or this repository. The signed serial-gate digest is an integrity binding, not a publication authorization; the separate human signer, protected environment reviewer, and one-item publisher controls remain mandatory. The platform receipt expires after 55 seconds; create the final publish authorization promptly and discard/recreate the receipt if any bound input changes or it expires.

### 4. Create the separate final human publish authorization

Run `python -m astra_v2.caption_lane_publish_signer` locally using the documented required arguments in that module's CLI, and include `--require-serial-jit-gate` for every nine-lane serial candidate. The signer must verify the current queue/release authorization and the fresh platform receipt, reject a receipt without the observer-signed `serial_jit_gate_sha256`, and carry that exact digest into the signed one-use authorization. The publisher's authorization verifier then compares the signed authorization digest with the separately verified platform receipt, so replacing either side breaks validation. The signer also enforces reviewer independence and produces the one-use authorization outside the sealed bundle. Keep the private signing key local and protected. The flag is optional only for the existing non-serial one-item flow.

Do not infer or substitute `made_for_kids`; make the required explicit classification. The final authorization is short-lived and bound to the exact queue-write preview and media hashes.

### 5. Seal and publish exactly one item

Upload the complete staging bundle as an artifact from a successful workflow run on this repository's `main` branch. Manually dispatch `.github/workflows/astra-caption-release-bundle.yml` with that exact source run ID and artifact name. Its `publish_after_release` input defaults to true. After a successful seal, `ASTRA Caption Release Publish Coordinator` automatically dispatches the one-item publisher when the signed publish-intent artifact says true. Do not also manually dispatch the publisher for the same release.

Live publication still requires the protected `astra-caption-publication` environment approval, `ASTRA_CAPTION_LANE_EXECUTE=1`, all trusted public keys, complete YouTube OAuth credentials, and the expected channel identity. The coordinator does not bypass or satisfy these gates. The publisher consumes the one-time attempt before calling YouTube. Do not retry if the result is ambiguous or a run fails after the attempt is consumed.

### 6. Verify and reconcile before preparing the next lane

A lane is complete only when the publisher result confirms all of the following:

- `status=public_upload_confirmed`
- `published=true`
- `privacy_status=public`
- `upload_status=processed`

Then verify that the publisher reconciled the upload and attempt ledger to `astra-state`. Record the before/after state commit and exact candidate/video IDs in the serial journal. The next lane's fresh-preflight must bind to the new `astra-state` commit, not the previous lane's commit.

Only after reconciliation is confirmed should the next lane be staged, reviewed, observed, and signed. If any upload, readback, or reconciliation is indeterminate, stop the sequence and reconcile manually. Never move to the next lane or automatically retry.

## Automation boundary

The local platform observer and final human signer are intentionally local, separate trust boundaries. The GitHub release-bundle workflow verifies already-created evidence; it does not generate the local observer receipt or final publish signature. Do not move private keys into GitHub to remove this boundary.

The observer revalidates and signs the serial JIT gate digest, and the final signer can require that binding with `--require-serial-jit-gate`. The release coordinator can automatically hand one sealed candidate to the existing publisher, but it does not automate human review, local evidence creation/signing, or serial preparation of the next lane. This authorization permits unattended upload only after each candidate independently carries the existing valid signed evidence; it does not authorize fabricated/reused signatures, stale receipts, skipped review, or bypass of the protected publication environment. A safe state-aware multi-item dispatcher remains unimplemented. The one-item publisher remains enabled throughout.
