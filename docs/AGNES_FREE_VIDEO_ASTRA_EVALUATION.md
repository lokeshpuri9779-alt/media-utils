# Agnes Free Video Generator — ASTRA isolated evaluation

## Decision

Reuse the upstream project as a reference and optional video-generation backend, not as ASTRA's end-to-end story/rendering pipeline.

Upstream: https://github.com/uglylee/free-video-generator  
License: MIT (upstream LICENSE checked 2026-12-29; retain its copyright and license notice if source files are copied).  
Relevant upstream implementation: `core/api/agnes_video.py`.

## Verified integration facts

- The upstream client submits video jobs to `https://apihub.agnes-ai.com/v1/videos` and polls `https://apihub.agnes-ai.com/agnesapi?video_id=...`.
- It requires an `AGNES_API_KEY`; open-source code alone does not grant API access.
- The upstream README describes the Agnes text, image, and video APIs as free and claims a 16-request/minute shared rate limit. These are provider/project claims, not an independently verified service-level guarantee. Quotas, eligibility, availability, terms, and model access can change.
- The upstream video model is `agnes-video-v2.0`. Its client contains duration presets up to 20 seconds, but the 720p frame cap reduces the 18/20-second presets to 409 frames at 24fps (about 17 seconds). Resolution tiers have different frame caps.
- Upstream also bundles a FastAPI web app, task manager, screenwriter, TTS, subtitle and MoviePy pipeline. ASTRA should not import that whole application or replace its existing narration, captioning, compositor, source provenance, review, or publication controls.
- The upstream README describes the project as early-stage and notes occasional frame instability and deformed complex actions.

## ASTRA integration shape

1. Keep this provider disabled by default. Require all three: `ASTRA_AGNES_VIDEO_ENABLED=1`, `ASTRA_AGNES_FREE_CONFIRMED=1`, and `AGNES_API_KEY`.
2. Add a small optional client adapter for one bounded clip at a time. No automatic calls during CI, scheduled batches, or publishing workflows.
3. Preserve ASTRA-authored scripts, factual source verification, scene prompts, narration (Kokoro), captions, compositor, asset provenance, decoded-frame checks, and human review.
4. Treat Agnes output as an untrusted candidate asset. Validate downloaded media, duration, dimensions, codec, integrity hash, and content-type before passing it to ASTRA's existing renderer acceptance gate.
5. Use short clip segments (target 5–10 seconds) rather than requesting a single 55–60-second generation. The current documented frame limits make a single 60-second 720p clip unsupported by the upstream client configuration.
6. Do not upscale or publish automatically merely because generation succeeded. The visual must pass the same independent visual review and renderer acceptance requirements as all other outputs.
7. Do not silently fall back to paid providers. On missing key, disabled free confirmation, quota exhaustion, provider errors, or timeout, stop the Agnes lane and preserve a resumable failure record.

## Cost and security policy

- No API call is made unless the explicit opt-in flags and key are present.
- No credentials are written to source files, artifacts, logs, task prompts, or GitHub Actions output.
- Do not add `AGNES_API_KEY` to repository variables or secrets until the user has obtained the key and explicitly authorized connecting it.
- No new account creation, billing setup, paid plan, or external spending.
- The free-tier label is not a guarantee of unlimited availability or zero future cost; re-check provider terms before any production enablement.

## Acceptance sequence

- [x] Add a disabled-by-default clip adapter and mocked HTTP contract tests; no live credentials in CI.
- [ ] Confirm the secret-free contract workflow passes.
- [ ] Verify disabled-by-default behavior and explicit free-tier confirmation.
- [ ] Verify request payload bounds, polling timeout, cancellation, safe error handling, and no credential leakage.
- [ ] After user supplies/authorizes a valid key, run one manually triggered, single-clip canary only.
- [ ] Inspect generated frames and audio/video metadata; compare visual quality, latency, failures, and actual free quota.
- [ ] Pass the clip through ASTRA's renderer acceptance gate with ASTRA narration, captions, and source provenance.
- [ ] Keep the provider out of nine-lane scheduled production until the canary passes and quota/cost constraints are documented.

## Scope exclusion

This evaluation does not vendor the upstream app, install its full dependency set, call Agnes from GitHub Actions, alter the default renderer, approve visual content, or publish videos. The new contract workflow exercises mocked HTTP only.
