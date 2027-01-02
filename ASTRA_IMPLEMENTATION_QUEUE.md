# ASTRA IMPLEMENTATION QUEUE

Status legend: [ ] queued  [~] in progress  [x] completed  [!] blocked

## P0 — Immediate production blockers
[x] Replace Python per-frame premium renderer with FFmpeg-native renderer
[x] Preserve verified/public-domain media gate
[x] Preserve Kokoro neural voice + music mix
[x] Support procedural/mechanism scenes with one-frame fallback
[x] Validate 1080x1920 / 30fps MP4 output
[x] Keep premium pilot at ₹0 and watermark-free
[x] Inspect fast-render artifact visually and score actual output quality
[x] Fix any remaining visual defects found in inspection
[x] Add automated contact-sheet + representative-frame artifact for every pilot
[x] Add render-time metrics and fail if fast path regresses badly

## P1 — Fast production renderer
[x] Add shot transitions (cut / crossfade / dip / whip where appropriate)
[x] Add dynamic crop/position rules based on subject framing
[x] Add caption emphasis/highlight timing without permanent caption cards
[x] Add hook-specific opening treatment for first 1.5 seconds
[x] Add pattern interrupt around 35–55% retention point
[x] Add stronger payoff/end-frame visual treatment
[x] Add per-story motion profile instead of identical zoom behavior
[x] Add fallback when external media is portrait/low-resolution/awkwardly framed
[x] Add scene-level quality checks before final mux

## P2 — Creative quality system
[x] Integrate fast renderer into premium_batch_review.py
[x] Compare FFmpeg-native vs Studio vs HyperFrames automatically
[x] Choose best renderer per story/scene rather than globally
[x] Add visual diversity penalty for slideshow-like repetition
[x] Add empty-space penalty
[x] Add text-density penalty
[x] Add static-shot penalty
[x] Add hook-legibility / safe-area checks
[x] Add audio balance and clipping checks
[x] Add story pacing score using actual rendered scene durations
[x] Keep fail-closed quality threshold before publish eligibility

## P3 — Content catalog
[ ] Expand production-ready factual stories beyond Moon + ISS
[ ] Promote Mercury story after media + quality pass
[ ] Promote Mars story after media + quality pass
[ ] Promote Saturn story after media + quality pass
[x] Add science / technology / history / geography factual templates
[x] Add topic freshness/source verification layer for current-event stories
[x] Add duplicate-topic and near-duplicate hook prevention

## P4 — Shorts production automation
[x] Route approved stories through fast renderer by default
[x] Keep uploads PRIVATE during review phase
[x] Add metadata generation: title / description / tags / attribution
[x] Add thumbnail/frame selection
[x] Add upload retry logic that respects YouTube quota/errors
[x] Add daily production budget/rate limiter
[ ] Add multi-channel routing only after channel credentials validate
[x] Add post-upload verification
[x] Add analytics ingestion and feedback into story selection

## P5 — Long-form
[ ] Build scene-oriented long-form plan from same factual engine
[ ] Use mixed renderer strategy for long-form sections
[ ] Add chapters
[ ] Add long-form pacing rules
[ ] Add B-roll reuse limits
[ ] Add attribution/end-card where required
[ ] Add long-form private-upload validation

## P6 — Distribution
[ ] Keep YouTube as first validated publishing target
[ ] Add platform-neutral export package
[ ] Add Shorts/Reels/TikTok-compatible metadata variants where permitted
[ ] Add per-platform duration/aspect/codec validation
[ ] Do not bypass platform automation restrictions or quotas

## P7 — Reliability / cost guardrails
[x] Fail closed on any paid provider unless explicitly approved
[~] Record estimated + actual provider cost per render
[x] Watermark-free provider requirement
[x] No disposable-account/free-credit bypasses
[x] Provider health/fallback registry
[x] Cache media + voice assets between runs where GitHub supports it
[x] Avoid reinstalling heavy packages when reusable cache/runtime path exists
[x] Add failure diagnosis summary to each run artifact

## Approval boundaries
Astra may proceed automatically for safe, reversible, zero-cost repository/code/workflow changes.
Explicit user approval is required before:
- spending money or enabling a paid API/provider;
- switching review uploads from private to public;
- creating/using new external accounts or credentials;
- making irreversible destructive changes;
- making legal/financial commitments on the user's behalf.

## 2026-10-10 verified runtime priorities
- [x] Adjust procedural catalog tests: 16 is an upper bound; diversity-constrained histories can produce 15 safe stories. Commit 9edd155d29e438a7096a1f6324ff360316b25168.
- [ ] Confirm a fresh preload workflow passes the procedural test and produces an approved MP4; previous four lanes failed on two exact-count assertions (run 38028251380).
- [ ] Run the long-form 24-hour cooldown regression suite on the updated main branch.
- [ ] Keep Shorts publication moving even if a queued long-form artifact is cooling down; test per-format queue selection.
- [ ] Build and test dedicated long-form preloading; existing preload_worker calls make_candidate (Shorts) only, despite publisher ASTRA_LONG_ENABLED=1.
- [ ] Validate 1920x1080 long render time, resource usage, audio, licensing, and original narrative quality before enabling unattended long-form publishing.
- [ ] Verify the first publicly processed long video ID and track actual long-form publication cadence separately from Shorts.
- [ ] Gather real YouTube audience and monetization metrics only when connected analytics permit; do not infer them from uploads.

- [ ] Optimize full preload-buffer runs: skip dependency installation when 24 approved artifacts are already queued (observed 2026-10-10).


## Generated cartoon assets for Shorts (2026-10-18)
- [~] Wire manifest-approved, locally stored generated art into Studio Shorts scenes; invalid/missing assets keep the existing renderer fallback.
- [ ] Add individually cropped, alpha-validated PNGs from the generated ASTRA atlas pack under `art/assets/`; composite atlas sheets must not be used as character cutouts.
- [ ] Run asset-library tests and a 1080x1920 sample render; verify no checkerboard remnants, halos, clipping, or character-scale regressions.
- [ ] Keep Shorts upload visibility and publication safeguards unchanged until the rendered sample passes QA.


## Generated asset production gate (2026-10-18)
- [x] Reject low-resolution atlas thumbnails before enlarging them into 9:16 backgrounds or foreground sprites.
- [x] Add a manifest validator for transparency, dimensions, path safety, and approval status.
- [ ] Import individually rendered high-resolution ASTRA characters, props, and vertical backgrounds; the composite overview sheet alone is not production-ready.
- [ ] Run the validator and render a sample Short with registered generated art before marking deployment complete.


## Shorts story-supply incident — 2026-10-18
- [x] Confirm publisher preflight is authorized but latest outcome is `quality_skip`, not an upload.
- [x] Identify zero remaining production-ready authored stories after history exclusions.
- [x] Add 12 fresh authored causal plots to the existing Story Forge catalog without promoting the old 996 drafts.
- [ ] Verify CI and next publisher result; resolve only after a public YouTube URL is confirmed.

## Editorial shortlist intake — Batch 813 (2026-10-20)
- [x] Export full shortlist payloads and pending, content-bound decisions through the existing review-packet module.
- [x] Connect the checked-in reviewed pair to the existing Shorts publisher and preload intake.
- [x] Add GitHub Actions coverage for actual configured paths and complete current history.
- [ ] Confirm this PR's Actions checks and the persisted review bundle after merge.
- [ ] Review and, where needed, rewrite shortlisted stories; record explicit decisions against final payload hashes.
- [ ] Confirm a new verified YouTube upload separately from intake/CI success.

## Optional technology integrations — isolated evaluation
[x] Pin Explainer Video v4.0.0 upstream revision/licence/lockfile; focused upstream unit tests, 9:16 visual readcheck, and isolated 1080x1920/30fps/60-frame H.264 smoke render passed. [ ] Longer-form render, visual comparison against ASTRA FFmpeg/Studio, and editorial/asset rights review remain before production consideration.
[x] Render and inspect pinned HyperFrames v0.10.79 self-contained 1080x1920/30fps/150-frame portrait sample; lint and ffprobe passed. [ ] Complete same-manifest visual/runtime comparison against FFmpeg/Studio before any production decision.
[x] Add a pinned, secret-free Cinetic Studio v3.1 isolated GitHub Actions evaluation workflow and contract tests; keep Cinetic dependencies out of production requirements.
[x] Execute the pinned Cinetic workflow; inspect the passing 120-frame/stereo-AAC suite, verified 360 KiB skill package, dependency footprint, and artifact hashes.
[x] Add an optional ASTRA-to-Cinetic creative-brief/scene-manifest exporter with contract tests; keep it out of scheduled and publishing workflows.
[x] Render and inspect the Cinetic 1080x1920/30fps, 120-frame, 4-second visual-only portrait sample; ffprobe and frame inspection passed.
[ ] After visual smoke passes, run an ASTRA-originated sample with real ASTRA narration, captions, and source metadata; compare visual quality, render time, memory, and output integrity against Studio before considering any renderer switch.
[~] Evaluate Agent-Reach as a public discovery-only adapter: pinned MIT source, focused public-first/URL-security/channel tests and unauthenticated GitHub API search passed; multi-platform trend freshness and ASTRA source-verification handoff remain pending.
[ ] Add optional adapter contracts and deterministic tests only after successful isolated benchmarks.
[ ] Run review-only canaries; do not alter OAuth, upload visibility, release signing, quota, duplicate, spacing, or publisher execution controls.
[ ] Confirm all integrations require no paid API, hosted rendering, new account, or additional recurring cost.

Design and acceptance criteria: [docs/ASTRA_NEW_TECHNOLOGY_INTEGRATIONS.md](docs/ASTRA_NEW_TECHNOLOGY_INTEGRATIONS.md).


## Renderer acceptance contract — 2026-12-28

[x] Add an isolated, fail-closed artifact acceptance gate for ASTRA-originated renderer outputs (portrait H.264, 30fps, AAC-compatible narration, captions, source provenance, story/renderer identity, artifact integrity).
[x] Add regression tests proving silent visual-only smoke renders and incomplete caption/provenance packages are blocked.
[x] Add a separate secret-free GitHub Actions contract workflow; no publisher/OAuth/visibility behavior changed.
[x] Run the isolated acceptance workflow successfully (run 52228528086; compile + six tests passed). [ ] Apply the gate to an ASTRA-originated sample with real narration, captions, and source metadata before deciding whether any optional renderer qualifies.

[x] Harden the renderer gate with required MP4 SHA-256 verification, structural SRT/timing checks, and HTTP(S)-only source URL validation; add regression cases. CI passed on run 52228869384 (compile + 11 tests).


[x] Wire the existing nine-lane ASTRA caption batch to produce an MP4 hash/provenance manifest and ffprobe report, then attach a fail-closed renderer acceptance JSON to each review artifact. Acceptance failure is recorded as review-blocked and does not stop artifact upload or alter publishing. [x] Preserve source title, URL, publisher, publisher domain, publication time, and source-authored summary in the review manifest; add regression coverage. CI run 52229585898 was queued for the adapter/test change. [x] Add a daily 13:17 UTC schedule to the lightweight renderer acceptance contract workflow, retaining push/PR and manual triggers. Push-triggered CI run 52230014239 was queued at the time of this update. [ ] Inspect the first scheduled batch artifact containing renderer-acceptance.json and confirm the real-world gate outcome; sources remain mandatory for review eligibility.


## Creative-lane renderer provenance policy — 2026-12-28

[x] Carry the generator's explicit editorial evidence classification into the renderer manifest.
[x] Permit source-free review eligibility only for explicitly non-factual creative lanes; factual/claim-sensitive lanes remain source-required.
[x] Add regression tests proving the creative exemption works only when all editorial flags match and factual lanes cannot claim it.
[x] Acceptance workflow passed (run 52230555502; compile + 18 tests).
[ ] Inspect a newly scheduled batch artifact after this change; verify manifest classification, source policy, ffprobe and acceptance report against the actual MP4. Review eligibility is not publication approval.

## Agnes Free Video Generator — isolated evaluation (2026-12-29)

[~] Verify upstream MIT license, API endpoints, key requirement, documented model/frame limits, and provider's free-tier claims. Record an isolated ASTRA integration plan; keep provider disabled and out of scheduled/publishing workflows. [ ] Add mocked adapter contract tests. [ ] Run one manually triggered clip canary only after a valid key is supplied and the user authorizes its use. [ ] Validate ASTRA narration, captions, provenance, renderer acceptance, and human visual review before any production consideration.

See [docs/AGNES_FREE_VIDEO_ASTRA_EVALUATION.md](docs/AGNES_FREE_VIDEO_ASTRA_EVALUATION.md).
