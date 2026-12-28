# ASTRA optional technology integrations

This document records four approved candidates for isolated evaluation and eventual optional integration. It does not install dependencies, replace the current renderer, alter publishing, or authorize paid services.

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

### 3. Cinetic Studio — agent-directed motion design

Upstream: https://github.com/Leonxlnx/cinetic

Current release reviewed: v3.1.0 (released 2026-12-26); pin the exact tested release/commit before any execution.

Intended ASTRA role:
- Optional motion-design workflow for polished technology/science explainers, launch-style sequences, kinetic typography, compositing, and transitions.
- Generate an editable project alongside the rendered film so scene timing, artwork, and copy can be revised deterministically.
- Evaluate the current Cinetic Studio path separately from the repository's legacy Remotion/HyperFrames kit; do not assume they share the same runtime or dependencies.
- Local rendering uses Python 3.10+, FFmpeg/ffprobe and libx264; optional drawing/audio/review packages include NumPy, SciPy, Skia, HarfBuzz, and OpenCV. Playwright/Chromium is optional for Canvas frame export.

Integration boundary:
- Cinetic Studio is an agent skill, not a drop-in CLI renderer or a callable ASTRA Python adapter. Its skill instructions need a coding agent to direct the work; the isolated evaluation validates the bundled local motion-design tools, not an autonomous ASTRA end-to-end Short.
- Treat Cinetic as an optional creative direction/scene-authoring layer, not a replacement for ASTRA's factual story engine, existing Kokoro narration, media licensing, captions, renderer fallback, or publisher.
- Prefer local rendering only. Do not use external paid music, hosted rendering, or paid APIs; check licences and attribution for all music, fonts, images, and effects before publication.
- Keep its Python environment isolated from the production publisher. Run smoke tests without YouTube secrets and enforce time, memory, frame-rate, dimensions, and output-size limits.
- Compare export quality and render cost/time against the current FFmpeg/Studio pipeline. If Cinetic requires heavyweight packages or exceeds free-runner limits, keep it as a manual/offline creative tool rather than a production dependency.

### 4. Agent-Reach — optional trend/research discovery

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
2. **Isolated smoke tests:** use a separate GitHub Actions job with no YouTube secrets; do not change the publishing workflow. Cinetic's pinned v3.1.0 offline suite is wired in `.github/workflows/cinetic-isolated-evaluation.yml`. Run `52169497033` passed: upstream checkout, Python dependencies, MIT licence check, compositor/typography/audio/export suite, and 120 progressive frames + stereo AAC + local-player checks. The 360 KiB verified skill package was uploaded as artifact `17999424944` (outer artifact SHA-256 `872f962ae5ff308d008c8ef92b6523009f29ea2b21320e5ce2356f7375016068`; inner skill ZIP SHA-256 `02002d7b93f9a4eee246006b34746c491c5410167f2be2ded55e5d8ae8942e74`). The artifact expires after seven days. The evaluation runner used Python 3.11, FFmpeg 8.0.1, NumPy 2.4.6, SciPy 1.17.1, skia-python 144.1, uharfbuzz 0.57.0, and OpenCV headless 5.1.0.95. This upstream suite is not yet an ASTRA 1080x1920 sample.
3. **Explainer Video benchmark:** render one science explainer and one geography/visual comparison in 9:16; inspect frames and check text, safe areas, deterministic output, and CPU/memory/time.
4. **HyperFrames benchmark:** render equivalent scenes from the same ASTRA manifest; compare output quality and runtime to FFmpeg/Studio. Do not enable cloud rendering.
5. **Cinetic benchmark:** create one short 9:16 technology explainer with local assets and existing ASTRA narration; inspect editability, typography, motion, audio sync, decoded output, dependencies, runtime, and resource use. Confirm all asset licences/credits.
6. **Agent-Reach benchmark:** collect a small public topic sample; check source URLs, timestamps, repeatability, rate limits, and whether results can be handed to the existing verification gate.
7. **Adapter implementation:** add only the smallest useful optional adapters after successful benchmarks. Pin versions and add tests.
8. **Canary review:** generate review-only artifacts; do not upload or change visibility as part of the canary.
9. **Production decision:** enable a candidate only if it improves quality or research coverage without violating the ₹0 additional paid-provider budget or existing reliability constraints.

## Acceptance criteria

- Existing tests and current renderer pass unchanged.
- Missing adapter or upstream outage does not break normal ASTRA production.
- No new paid provider, cloud render, secret, account, or recurring service is required.
- Explainer Video, HyperFrames, and Cinetic outputs pass 1080x1920/30fps, audio, caption, safe-area, visual QA, and artifact-integrity checks.
- Agent-Reach output remains labelled as unverified discovery until independently sourced and verified.
- No candidate can approve, seal, authorize, or publish a video.
- No changes to YouTube OAuth, upload visibility, release signing, quota, duplicate, spacing, or publisher execution controls.

## Current status

All four candidates are **approved for isolated evaluation only**. Cinetic's pinned, secret-free evaluation workflow passed on 2026-12-27. A review-only ASTRA handoff exporter and contract tests are committed. Cinetic is not installed into ASTRA's production runtime, and no candidate is production-enabled.


## ASTRA-specific Cinetic handoff

`astra_v2/cinetic_handoff.py` exports an already-directed ASTRA scene plan into a JSON handoff and Markdown creative brief. It is intentionally not called by scheduled jobs and cannot render, sign, queue, upload, or publish. It preserves minimum scene durations as minimums, not final narration timing. Tests run inside the isolated Cinetic workflow. See [ASTRA_CINETIC_HANDOFF.md](ASTRA_CINETIC_HANDOFF.md).


## Portrait rendering proof

The isolated smoke step passed on 2026-12-27. It calls Cinetic's own `stage.render` path to create a 4-second, 1080x1920, 30 fps, 120-frame H.264 portrait motion-graphics sample; ffprobe confirmed 9:16, progressive yuv420p, BT.709, 30/1 fps, and 4.0 seconds. The 173,988-byte sample is visual-only (no narration/audio), so it is not an ASTRA finished Short. The ASTRA-originated narration/caption/source-metadata comparison remains a separate acceptance item. [Successful run](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52170404533).


## Explainer Video isolated evaluation

The upstream repository is pinned to `doorlessai/explainer-video@59c67820c7d50dedc981f2fb9fe688d1c129d707` (MIT). The isolated workflow uses the lockfile-pinned `three@0.170.0` and `playwright-core@1.65.2`, installs npm dependencies with lifecycle scripts disabled, and installs a local Chromium browser. It runs the focused upstream repository-ingest unit tests, a 9:16 visual readcheck, and a silent 2-second 1080x1920/30fps render of the generic `local-vs-cloud-stack` demo. The upstream `npm test` suite was also attempted: its first five groups passed (including audio/TTS), but the sixth group timed out while browser-checking all 133 styles. The targeted workflow therefore tests the selected style directly rather than claiming the entire upstream catalogue passed. The final run [52173902031](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52173902031) passed all workflow steps; artifact [18001089683](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52173902031) contains the sample and ffprobe report. The sample is H.264/yuv420p, 1080x1920 (9:16), 30/1 fps, 60 frames, 2.000 seconds, 106,545 bytes, silent, progressive. SHA-256: `4444225027b960a6575fddd8a6d8a63ed5480c3af27f38dbd4954a4be47e2a3b`. The generic style's demo copy is illustrative and not approved for publishing. Longer-form quality/performance comparison and review of assets/copy remain required before production consideration. The demo's fixed copy contains comparative claims; treat its output as a renderer benchmark only, not publication-ready ASTRA copy. No TTS provider, paid service, API key, or YouTube credential is used.


## HyperFrames isolated evaluation

HyperFrames is pinned to `heygen-com/hyperframes@afa289a529646452fb9b69e71abe132c6bcf5f24` (Apache-2.0). The corresponding CLI package is `hyperframes@0.10.79` and requires Node.js 22.19+ and FFmpeg. The isolated workflow installs the CLI with lifecycle scripts disabled, downloads only its local Chromium runtime, and installs a pinned local GSAP dependency for a self-contained 5-second 9:16 composition. It runs locally without Studio sign-in, HeyGen credits, cloud rendering, external assets, paid APIs, or YouTube credentials. The workflow passed on 2026-12-27 (run [52172032981](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52172032981), artifact [18001105539](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52172032981)). HyperFrames rendered the self-contained composition as a 237,759-byte, 1080x1920, 30/1 fps, 150-frame, 5-second H.264/yuv420p/BT.709 MP4; ffprobe confirmed no audio stream. HyperFrames lint reported zero errors, warnings, or info findings. The MP4 SHA-256 is `f518b84aa4d2327b04920ba8ea98a1c90a891b48295889e093e5aec1c76c7e30`. This is a silent visual benchmark only; no ASTRA narration, factual copy, captions, or production publishing integration is enabled. The same-manifest visual/runtime comparison against FFmpeg/Studio remains pending.


## Agent-Reach public discovery evaluation

Agent-Reach is pinned to `Panniantong/Agent-Reach@af15a76c4a1debb6246e5d99cef1af0535bd56e3` (MIT, version 1.6.3). The isolated workflow installed the pinned source package without running its interactive `setup`, adding channels, opening a browser, reading cookies, or configuring API keys. Focused public-first dispatch, public fallback, channel contract, and URL-host security tests passed. A live unauthenticated `github-api` search returned three structured public repository results; no login, GitHub token, Exa, browser, or other provider credential was supplied. Run [52172169692](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52172169692); discovery evidence artifact [18000901554](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52172169692).

This is a narrow public GitHub connector smoke test, not a complete multi-platform trend benchmark. The upstream project supports optional login/session-based channels and an Exa hosted search backend; those are deliberately excluded. Any future ASTRA adapter must use only explicitly permitted public endpoints, retain source URLs/timestamps, and feed candidates through ASTRA's independent-source and claim-verification gates. No Agent-Reach code or dependencies are installed into ASTRA's production runtime.


## ASTRA-originated renderer artifact gate

Added `tools/renderer_acceptance_gate.py` with an isolated contract workflow at `.github/workflows/astra-renderer-acceptance-gate.yml`. The workflow passed on 2026-12-28 (run [52228528086](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52228528086)); compilation and all six acceptance tests passed. It checks one H.264 1080x1920/30fps/yuv420p video stream, a supported narration audio stream, positive duration, MP4 SHA-256 integrity, caption declaration (and SRT cue structure/order/duration bounds in sidecar mode), HTTP(S) source title/URL provenance, story identity, renderer identity, and a real artifact file. It returns review eligibility only; `eligible_for_publish` is always false. The 11 tests deliberately reject silent visual-only smoke renders, missing/malformed/out-of-range captions, missing or non-HTTP provenance, wrong dimensions/frame rate, missing/mismatched artifact hashes, and invalid caption modes. The hardened workflow passed on run [52228869384](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52228869384).

This closes a contract gap but does **not** mean the optional Explainer Video, HyperFrames, or Cinetic samples have passed ASTRA-originated narration/caption/source integration. Their existing visual-only samples remain evaluation artifacts, not production Shorts. The gate is not wired into publisher execution and does not modify OAuth, visibility, quotas, release controls, or publication workflows.


### Gate hardening — 2026-12-28

The acceptance contract now requires a manifest-supplied SHA-256 for the rendered MP4 and compares it to the actual file bytes. Sidecar mode validates SRT cue numbering/shape, timestamps, monotonic cue order, nonempty caption text, and that cue end-times stay within the probed video duration (250 ms tolerance). Source URLs must be HTTP(S). Regression coverage now includes hash absence/mismatch, malformed and out-of-range captions, and non-HTTP source URLs. This strengthens package integrity checks; it still does not prove spoken-word alignment, caption readability, source claim truth, or full audiovisual quality. The workflow remains isolated and review-only.


### ASTRA caption batch acceptance wiring — 2026-12-28

The nine-lane caption batch now attempts to create `renderer-manifest.json` from the generated candidate, rendered MP4 and optional `research-sources.json`. It records the MP4 SHA-256, candidate story identity, renderer identity and burned-in caption mode; it does not invent missing sources. The workflow runs `ffprobe` and the fail-closed acceptance gate, then includes `renderer-acceptance.json` in the review artifact. A blocked gate is retained as a review finding (`continue-on-error`); it does not prevent the review artifact from uploading, approve the candidate, write a production queue, or invoke the publisher. This is intentional because the gate is a review eligibility signal, not a production workflow control.

The new manifest builder has four local regression tests passing. The isolated acceptance workflow now includes the builder tests and is configured to run when either the gate, builder, tests, or nine-lane workflow changes. First live scheduled artifact inspection is still pending; factual/source eligibility will correctly remain blocked when the optional source collector returns no usable source records.

The source collector writes a JSON list containing publisher, publisher domain, publication time, and a source-authored summary in addition to title and URL. The review-manifest adapter now preserves those attribution/context fields (bounded in length) rather than reducing each source to only title and URL. The acceptance gate still checks the required title and HTTP(S) URL; summaries remain source-provided context, not verified claims. Regression coverage verifies the full attribution handoff. CI run [52229585898](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52229585898) was queued at the time of this update.


### Creative-lane source policy — 2026-12-28

The renderer manifest now carries the candidate's explicit editorial evidence classification into the acceptance report. Only a candidate explicitly marked `creative_lane`, with source context `not_applicable`, `human_fact_check_required=false`, and `publication_blocked=false`, may pass review eligibility without source URLs. This is intended for non-factual puzzles and clearly fictional creative work. Factual and claim-sensitive lanes remain source-required; source presence is still not a truth check. Regression tests prove that factual lanes cannot claim the exemption. The change does not make any candidate publish-eligible and does not modify upload or OAuth workflows. Acceptance CI passed on run [52230555502](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52230555502).


### ASTRA candidate-to-Cinetic handoff adapter — 2026-12-28

The review-only adapter now accepts the actual ASTRA candidate JSON shape (title, premise, question, ordered performance_scenes, optional research_sources, and explicit false approval/publication flags). build_handoff_from_candidate() preserves narration beat order and creates bounded visual directions from each spoken beat without inventing people, locations, facts, or events. write_candidate_handoff() and the --candidate-json CLI path persist a Cinetic handoff JSON and editorial brief without overwriting an existing package. The focused Cinetic contract suite passed 6 tests on run https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52231901822. The package writer has since gained a dedicated regression test; its CI run is pending.

This is still a handoff, not a completed render integration. The Cinetic portrait smoke renderer remains a separate hard-coded visual-only sample. No ASTRA candidate has yet been rendered through Cinetic with its real narration audio and time-aligned captions, and the renderer acceptance gate has not been applied to a Cinetic-produced ASTRA package. Production remains on the existing renderer; Cinetic is isolated and review-only.


### Opt-in ASTRA-originated Cinetic canary — 2026-12-28

The nine-lane batch workflow now exposes a manual-dispatch boolean, `run_cinetic_review`, defaulting to false. When explicitly enabled for a manual run, it checks out the pinned Cinetic Studio commit, consumes the generated ASTRA MP4 plus its matching `.captions.json` sidecar, extracts the original ASTRA narration audio, and uses the sidecar's exact scene IDs and timestamps for Cinetic scene cuts. It then builds a separate Cinetic renderer manifest and runs the existing fail-closed human-review acceptance gate. The normal scheduled workflow does not install Cinetic or spend additional render time; the existing renderer and publisher remain unchanged.

The performance-story path now preserves each candidate scene ID through `to_renderer_beats` and `Studio`, then writes `rayvan-short.captions.json` from the final Studio report's actual scene start/end times, spoken text, and burned-in caption QA receipt. The canary skips if a different ASTRA renderer did not emit this scene-timed sidecar. It also preserves authored `visual_prompt` text from the candidate rather than replacing it with generic narration-derived direction. Any Cinetic failure is non-blocking for the normal ASTRA artifact. The isolated integration test uses synthetic fixture audio/video to validate the extraction, timing, mux, and H.264/AAC contract. A real batch-produced ASTRA candidate still needs to be run with the manual option and its resulting artifact inspected before Cinetic can be considered production-ready.


### Cinetic integration validation — 2026-12-28

The corrected ASTRA-to-Cinetic integration suite passed on commit `c1ad318cd7242408f732a0ea20ce1b29ba4a2df1`, run [52234605826](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52234605826). The five focused candidate-renderer tests passed, including the opt-in integration test: it generated a synthetic 3-second source MP4 with an audio track, extracted that audio, applied exact ASTRA scene IDs/timestamps from the caption manifest, rendered a 1080x1920/30fps H.264 + AAC review MP4, and asserted two caption cues and `published=false`. The same workflow verified the pinned Cinetic Studio 3.1 commit and MIT licence, ran the upstream offline compositor/typography/audio/export suite, and passed a separate 4-second 1080x1920/30fps/120-frame H.264 visual smoke test. The full run and all steps completed successfully.

The uploaded evidence artifact is [astra-cinetic-isolated-evaluation](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52234605826/artifacts/18025422103), outer ZIP SHA-256 `d3e453c133411c16b68975646a5ffcce0e7983b20288f038bbdfeb457d1fb57d`; the bundled verified skill ZIP SHA-256 is `02002d7b93f9a4eee246006b34746c491c5410167f2be2ded55e5d8ae8942e74`. The portrait smoke sample is visual-only (no narration/audio), and the integration test uses synthetic fixture audio/video rather than a live ASTRA batch candidate. Therefore this validates the adapter's extraction/timing/render/mux contract, not a finished production story's editorial accuracy, narration quality, or visual quality.

The real candidate canary remains opt-in via the nine-lane workflow's manual `run_cinetic_review=true` input. It has not been dispatched in this evaluation because the available GitHub integration supports run/status inspection but not workflow-dispatch POST requests. No manual user action is represented as completed. Cinetic remains isolated and review-only; the normal renderer, YouTube OAuth, and publisher are unchanged. The five-minute queue check on the same commit passed and skipped both publisher wake-up steps because there was no pending upload to process.


### HyperFrames repeat evaluation — 2026-12-28

The isolated HyperFrames workflow passed again on commit `dc71d48f2e85ed4f102478966507b2f83050738c`, run [52236333645](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52236333645). All workflow steps completed, including pinned upstream identity and Apache-2.0 licence verification, ASTRA workflow-isolation contract tests, local Chromium diagnostics, portrait render, and MP4 technical validation. The evidence artifact is [astra-hyperframes-isolated-evaluation](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52236333645/artifacts/18026995445).

The artifact was downloaded and inspected: HyperFrames lint returned `ok=true` with zero errors, warnings, or info findings. ffprobe confirms H.264/yuv420p, 1080x1920, 30/1 fps, 150 frames, 5.0 seconds, no audio stream; MP4 SHA-256 is `f518b84aa4d2327b04920ba8ea98a1c90a891b48295889e093e5aec1c76c7e30`. Frame inspection confirms the composition renders the intended original ASTRA visual-system motion graphic. This remains a silent, self-contained visual benchmark: no ASTRA narration, factual story copy, captions, or production candidate is involved. The same-manifest comparison against FFmpeg/Studio and ASTRA-originated audio/caption integration remain untested. HyperFrames remains isolated and is not enabled in production.


### Repeat validation on documentation commit — 2026-12-28

The documentation-only commit `306c430874dd4bf2cf7c834814e1dc0400e35272` triggered five successful checks: story-motion tests [52237040777](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52237040777), Cinetic isolated evaluation [52237040727](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52237040727), HyperFrames isolated evaluation [52237040694](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52237040694), publish-queue check [52237040751](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52237040751), and Pages build [52237038558](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52237038558).

The Cinetic workflow again passed its handoff and workflow-isolation tests, its synthetic-source integration render with extracted fixture narration and exact caption timing, upstream offline suite, and separate portrait smoke render. The HyperFrames workflow again passed its isolated portrait render and technical checks. These are repeatable adapter/render-contract validations, not evidence that a live nine-lane ASTRA production candidate was dispatched or editorially approved.

The queue check read durable publisher state and skipped both the pending-upload status poller and verified publisher wake-up steps. No pending upload was processed in this run. Publisher execution was not disabled; it was simply not triggered by the queue state.


### First live nine-lane batch artifact review — 2026-12-28

Two manually dispatched runs on commit `dc71d48f2e85ed4f102478966507b2f83050738c` produced review packages: Science Explained run [52236743268](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52236743268), artifact [18026901970](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52236743268/artifacts/18026901970), and India GK run [52236768784](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52236768784), artifact [18027255813](https://github.com/lokeshpuri9779-alt/media-utils/actions/runs/52236768784/artifacts/18027255813). Both jobs rendered H.264/AAC, 1080x1920, 30 fps, with burned-in captions and passed the technical review-package gate. Neither candidate was approved, production-ready, published, or eligible for publishing. Their measured durations were 43.9 seconds and 26.23 seconds respectively, below the desired 55–60 second target; both used the permissive `publisher_any_duration_v1` profile. Each run generated one lane only, so both batch reports correctly marked the nine-lane batch incomplete.

Editorial review remains mandatory. Both packages classify source context as provided but unverified and require human fact-checking. The Science Explained script titled “The Quantum Leap in Drug Discovery” includes claims about a recent quantum-AI study and a 90% reduction in drug-development time that are not substantiated by the provided source context; its source pack is largely about Mistral Discovery and general AI-for-science. The India GK script “The Forgotten Heritage of Sarnath” also remains unverified pending direct claim/source review. These are review artifacts, not publishable outputs.

The Science Explained run manually enabled the optional Cinetic canary. The canary checkout and handoff succeeded, but the actual candidate render failed closed with `caption_manifest_source_mp4_checksum_mismatch`; the optional step's `continue-on-error` behavior left the overall batch green. Inspection of that older run's caption sidecar confirmed the checksum field was absent. The current `main` implementation now writes `source_video_sha256`, and the synthetic integration test passed on commit `44ea8bcde2132bfeff4f70330ea63c1b576fa1ef`; a new live canary on the current commit is still required. Cinetic remains review-only and the production renderer/publisher are unchanged.
