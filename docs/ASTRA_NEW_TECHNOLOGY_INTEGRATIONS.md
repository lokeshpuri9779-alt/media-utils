# ASTRA optional technology integrations

This document records three approved candidates for isolated evaluation and eventual optional integration. It does not install dependencies, replace the current renderer, alter publishing, or authorize paid services.

## Operating rules

- Keep the current FFmpeg/Studio production path as the default and fallback.
- Keep YouTube OAuth, publisher credentials, upload visibility, release signatures, quota controls, and one-item publication safeguards unchanged.
- Keep all three integrations optional. A missing package, failed install, unsupported runner, or failed render must fall back to the current production path.
- Do not add cloud rendering, paid APIs, hosted credits, or new account requirements. Local/open-source use only, within existing GitHub Actions resource limits.
- Pin tested versions/commits before production use; review each upstream licence, dependency tree, security posture, and maintenance state.
- Do not run arbitrary repository install scripts from an untrusted upstream project in a publishing job. Evaluate in a separate workflow/job with no YouTube secrets.
- No branch-protection prerequisite is introduced.

## Candidates and intended roles

### 1. Explainer Video — visual style/template library

Upstream: https://github.com/doorlessai/explainer-video

Intended ASTRA role:
- Optional scene/template source for science, geography, history, technology, business explainers, and visualized comparisons.
- Generate deterministic Three.js/WebGL/Canvas scenes from structured ASTRA story data.
- Prefer native 9:16 composition; verify 1080x1920 output, safe areas, legibility, narration/caption timing, and render resource use.
- Import only selected templates/styles and required source files after licence and dependency review; do not copy the entire upstream application into the production runtime by default.

Integration boundary:
- ASTRA remains responsible for story facts, source provenance, narration, captions, editorial QA, and publishing.
- Explainer Video supplies optional visual scenes only. It must not replace the story engine, source-verification gate, audio pipeline, or publisher.
- No style imitation that reproduces protected characters, logos, or channel branding; use original ASTRA visual identities.

### 2. HyperFrames — HTML/CSS/JS scene renderer

Upstream: https://github.com/heygen-com/hyperframes

Intended ASTRA role:
- Optional renderer for kinetic typography, charts, maps, data-driven explainers, product-style scenes, and reusable web-native motion graphics.
- Accept a bounded, validated ASTRA scene manifest and render deterministic frames/video locally.
- Benchmark headless-browser and FFmpeg requirements against the existing FFmpeg/Studio renderer.

Integration boundary:
- Keep HyperFrames as an experimental renderer adapter, not the global default.
- Run it without publisher credentials and without network access to arbitrary URLs by default.
- Only allow local, manifest-listed assets; enforce render timeout, memory/output-size limits, fixed dimensions, and deterministic inputs.
- Compare visual quality, render time, artifact validity, and runner compatibility against the existing renderer. Retain existing renderer as fallback.

### 3. Agent-Reach — optional trend/research discovery

Upstream: https://github.com/Panniantong/agent-reach

Intended ASTRA role:
- Optional discovery adapter for public YouTube, Reddit, X, GitHub, and other supported public sources.
- Produce candidate topic leads, URLs, timestamps, platform/source labels, and retrieval diagnostics.
- Feed leads into ASTRA's existing source collector and claim-verification process; never treat popularity, search snippets, or an Agent-Reach result as factual evidence.

Integration boundary:
- Agent-Reach is discovery only. ASTRA's existing independent-source and publisher-authored-context requirements remain authoritative.
- Use only permitted public access methods and respect platform terms, rate limits, robots/access restrictions, and privacy.
- No login cookies, personal accounts, private content, credential harvesting, or bypass of access controls.
- Disable unsupported or blocked source connectors cleanly. No paid API keys or hosted services.
- Do not let a trend score alone create, approve, or publish a script.

## Proposed adapter contract

Each adapter should expose a small command-line interface and write a versioned JSON result:
- `capabilities`: supported modes, aspect ratios, and whether the adapter is available.
- `inputs`: explicit manifest path and local asset paths only.
- `outputs`: artifact path, renderer/source version, duration, dimensions, and diagnostics.
- `status`: `success`, `skipped`, or `failed`; never silently substitute fabricated data.

Adapters must not receive YouTube secrets. The existing ASTRA coordinator decides whether an output is eligible for review. The existing release and publishing gates remain separate.

## Evaluation sequence

1. **Repository and licence review:** inspect upstream README, licence, dependency manifests, install scripts, security advisories, and recent maintenance.
2. **Isolated smoke tests:** use a separate GitHub Actions job with no YouTube secrets; do not change the publishing workflow.
3. **Explainer Video benchmark:** render one science explainer and one geography/visual comparison in 9:16; inspect frames and check text, safe areas, deterministic output, and CPU/memory/time.
4. **HyperFrames benchmark:** render equivalent scenes from the same ASTRA manifest; compare output quality and runtime to FFmpeg/Studio. Do not enable cloud rendering.
5. **Agent-Reach benchmark:** collect a small public topic sample; check source URLs, timestamps, repeatability, rate limits, and whether results can be handed to the existing verification gate.
6. **Adapter implementation:** add only the smallest useful optional adapters after successful benchmarks. Pin versions and add tests.
7. **Canary review:** generate review-only artifacts; do not upload or change visibility as part of the canary.
8. **Production decision:** enable a candidate only if it improves quality or research coverage without violating the ₹0 additional paid-provider budget or existing reliability constraints.

## Acceptance criteria

- Existing tests and current renderer pass unchanged.
- Missing adapter or upstream outage does not break normal ASTRA production.
- No new paid provider, cloud render, secret, account, or recurring service is required.
- Explainer Video and HyperFrames outputs pass 1080x1920/30fps, audio, caption, safe-area, visual QA, and artifact-integrity checks.
- Agent-Reach output remains labelled as unverified discovery until independently sourced and verified.
- No candidate can approve, seal, authorize, or publish a video.
- No changes to YouTube OAuth, upload visibility, release signing, quota, duplicate, spacing, or publisher execution controls.

## Current status

All three candidates are **approved for isolated evaluation only**. They are not installed or production-enabled by this document.
