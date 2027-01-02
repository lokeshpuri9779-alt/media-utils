# Signed publish manifest — long-form + nine-lane auto-publish design

Goal: every long video and Short uploaded with 100% automation at ₹0,
without weakening quota, copyright, originality or publication gates.
Removing human sign-off (PR #1696 direction) is rejected; instead the
sign-off becomes one signature over an exact manifest.

## Flow

1. **Supply** — nine-lane bridge queues gate-passing Shorts packages as
   `awaiting_signed_authorisation`; long-form compile plans (8–12 min,
   bridge narration, rights attestation, ≥3 chapters) join the same queue.
   Nothing in this layer approves or publishes.
2. **Manifest** (`astra_v2/publish_manifest.py`, opt-in) — admits only
   packages with complete gate evidence (media QA, originality, copyright
   attestation, factual sources or explicit not-applicable, dedupe), a
   content SHA-256, a non-retired lane, and non-near-static motion QA.
   Caps fail closed: Shorts/day (ramp stage), long-form/day, per-lane cap,
   and a quota-unit budget covering the upload estimate. Rejected
   packages are named with reasons; missing evidence never passes.
3. **Signature** — the owner signs the manifest hash once (scope = exactly
   those package ids, expiry, revocable). A widened/blanket scope, hash
   mismatch, expiry or revocation fails closed. This replaces N per-video
   sign-offs with one reviewable batch, at India prime slots
   (07:00/13:00/16:00 IST Shorts; long-form Friday 16:00–19:00 IST).
4. **Publisher (existing, unchanged)** — re-verifies the manifest hash and
   authorisation at upload time, reserves quota in its own ledger, honours
   its kill switch and blocked-until state, uploads through the existing
   safeguards only, and writes back a verified receipt per video. No
   receipt, no "published" claim. A policy/originality signal stops the
   ramp and revokes outstanding manifests.
5. **Measure** — receipts feed the uploads tracker; analytics learning
   resumes when the YouTube Analytics scope is re-authorised.

## Invariants

- `publisher_eligible` stays `False` everywhere in this layer; the
  publisher remains the sole publish path.
- Standing owner approval is encoded as scoped, expiring, revocable
  manifest signatures — never as a blanket bypass.
- Volume follows the staged ramp (2→4→8→16→32→48→66) gated on supply,
  quota headroom and policy signals; caps in the manifest enforce the
  current stage.
- Long-form stays a separate pipeline until a signed compile is published
  and measured; compiles need new bridge narration (reused-content gate).

## Bridge queue wiring (2027-01-02)

`build_manifest_from_bridge_queue` builds a manifest directly from a
nine-lane supply-bridge result. The bridge queue now preserves the gate
evidence it verified (media QA, originality, copyright attestation,
factual sources or explicit not-applicable, dedupe) plus the rendered
artifact's `content_sha256`, `duration_s` and `motion_qa` when the
candidate carries them; missing identity stays missing and manifest
admission fails closed. Only entries still
`awaiting_signed_authorisation` with `approved`/`publisher_eligible`
explicitly `False` convert — anything else is rejected by name. Planned
`target_seconds` is never treated as a rendered duration.

## Publisher-side re-verification

Before uploading any package from a signed manifest, the publisher calls
`publisher_reverify(...)` for that single package. It re-derives the
manifest hash from the package list, re-checks the authorisation, binds
the upload to the exact rendered bytes (`actual_content_sha256`), and
enforces quota headroom, the kill switch and duplicate-receipt
protection. Defaults are safe (no quota, kill switch engaged), so a
forgotten argument cannot publish. It never uploads; the existing
publisher still owns quota reservation, the upload and the receipt.

## Batch preflight (report-only)

`preflight_manifest_packages(...)` runs the publisher-side
re-verification for every package in manifest order and simulates quota
consumption, so a batch that would exhaust the day's quota mid-way (or
hit the kill switch, a byte-hash mismatch or a duplicate receipt) is
visible before any upload starts. Defaults are safe — no quota, kill
switch engaged, no hashes supplied — so a bare call blocks everything
with named reasons. It is report-only: it never uploads or approves,
`publisher_eligible` stays `False`, and the publisher must still
re-verify each package at upload time and write back its receipt.
