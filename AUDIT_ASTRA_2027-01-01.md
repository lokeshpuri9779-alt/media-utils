# ASTRA Video Engine — Full Audit (2027-01-01)

Repo: `lokeshpuri9779-alt/media-utils` @ `8f0430f` (main). Scale: 1,464 files,
1,201 Python, 146 GitHub Actions workflows, 640 test files in `tests/`.
Method: seven parallel read-only audits (master pipeline/queues; scene/character/
animation/diversity; narration/subtitles/SFX/music; rendering specs/FFmpeg QA;
GitHub Actions; YouTube quota/copyright/approvals/long-form; tests/dependencies),
evidence cited by file path. No workflows were triggered; nothing was published.

## Headline verdict

Safeguard design is unusually strong: default-off publishing, signed one-time
caption-lane authorization with a pre-committed attempt ledger, channel lock,
no-retry-on-indeterminate uploads, public+processed receipt rule, ₹0 paid-API
policy enforced in code (`astra_v2/spending_policy.py`), CPU-only pinned deps.
The weaknesses are structural: several well-tested systems are unwired, the
declared master pipeline is a contract nobody enforces, 60 FPS / 55–60 s are
not what production emits (30 fps, no duration minimum — a documented policy),
and several QA gates validate self-reported metadata instead of the artifact.

## Requirement-by-requirement

### 1. Audit before changing anything — DONE (this document)
Current state: complete. Gap: none. Risk: audit is static; some claims (e.g.
exact CI coverage) are inferred from naming/wiring, not measured.

### 2. Preserve master pipeline + safeguards
Current: three real pipelines exist — (i) declared master contract
`astra_pipeline.py:MASTER_PIPELINE` (referenced only by its own test; stage
order/receipts unenforced), (ii) ASTRA V2 Studio publisher
(`astra-v2-publish-queue-check.yml` cron → `astra-v2-publish.yml` →
`astra_v2/run.py`, auto-publish default OFF), (iii) caption-only lane
(parallel batch → signed review → release bundle → coordinator →
`astra-caption-lane-publish.yml`, environment-gated, execute default '0').
Legacy publishers are `if: false` stubs. Well-tested orchestration modules
(`durable_orchestrator.py`, `astra_v2/adaptive_queue.py`, event queue bridge)
have zero production callers.
Gap/risk: "master pipeline" is convention, not a gate; two live-capable
publishers; fixes can land in dead modules. Planned: emit/validate stage
receipts against the contract; wire or deprecate dead orchestrators (follow-up,
not in this change set — too invasive to do safely in one pass).

### 3. Improve original video/scene generation
Current: deterministic free story catalogs (`astra_v2/free_story_engine.py`,
`original_stories.py`), fail-closed directed-scene contract
(`directed_scene_contract.py`), approved-art binding by SHA-256
(`story_art_direction.bind_reviewed_scenes`), free-tier image providers
disabled by default with 429 failover (`omniroute_image_assets.py`).
Gap: scene intent inferred by regex/taxonomy; only 4 of 7 free arcs are
production-ready; `visual_intent` sometimes equals narration text.
Planned fix: structured scene spec + capability matrix (follow-up).

### 4. Character consistency, animation, transitions, diversity
Current: within-story procedural identity is deterministic (story seed →
palette/costume/accessory, `procedural_visual_library.py`); Mara human rig is
locked but narrow; ~26-action vocabulary, pure motion curves; novelty gates
(`creative_identity.py` 0.82, `shorts_novelty.py` Dice 0.88).
Gaps: AI character consistency is prompt-only — `generate_image()` takes no
seed/reference image; approved character registry has `"reference_artwork": {}`
and `art/manifest.json` is empty; cross-episode procedural seeding uses
content_id, not character/bible ID. Fiction has no designed transitions
(hard cuts; pose/camera phase resets per beat). Diversity fingerprints measure
director labels, some never rendered; perceptual dHash reuse check
(`visual_diversity.py`) is diagnostic-only and unwired. Batch diversity rules
in `ASTRA_CONTENT_DIVERSITY.md` are not implemented as selection logic.
Planned: seed/reference plumbing with fail-closed provider capability checks,
transition planner + continuous phase clock, pre-render diversity gate with
rendered facts, batch selector (follow-ups, in that order).

### 5. Local narration, subtitles, SFX, music
Current: single local engine Kokoro-82M ONNX, SHA-verified model cache, one
voice (`af_heart`, en-us), fail-closed on empty audio; clause-aware caption
segmentation; burned-in captions with character/word-weighted estimated timing
(honestly labelled not-forced-alignment); faster-whisper caption QA (coverage/
order thresholds) in Studio path; fully procedural numpy music/SFX with voice
ducking; single-pass loudnorm −14 LUFS.
Gaps: caption timing never aligned to speech and QA never compares manifest
times to recognized word times; caption lane has no music bed and no ASR QA;
music bed identical per genre (fixed seed 2104); no SRT/VTT deliverable; no
post-encode loudness verification; no spoken-text normalization (numbers,
currency, names); `voice_plan(max_duration=…)` ignores the parameter.
Planned: forced alignment on clean narration WAV via existing faster-whisper,
seeded procedural music, SRT/VTT export + readability QA, ebur128 gate
(follow-ups). This change set adds the 55–60 s duration profile (req. 6).

### 6. Vertical 1080×1920, 60 FPS, 55–60 s Shorts
Current: 1080×1920 genuinely enforced everywhere (`output_contract.py`,
renderers, acceptance gate). **60 FPS is not emitted anywhere** — 30 fps is
hard-coded and actively enforced (`caption_only_renderer.py` raises on other
fps; manifests reject `fps != 30`). **55–60 s is not enforced** — duration
profiles have no/weak minimums (`publisher_any_duration_v1` 0–60 s,
`loki_short_max_60_v1` no minimum), genre targets are 8–36 s, and docs record
renders of 26–44 s under a documented "never pad" policy. One stale test
(`tests/test_caption_duration_profiles.py`) disagrees with the signed
`publisher_short_50_60_v1` profile (actual: exclusive 45–65).
Risk: flipping fps/duration is a product-policy change with real cost
(measured locally: 60 fps ≈ +81% encode wall, +50% bytes at same settings;
Pillow composition doubles) and breaks signed-bundle contracts if done by
mutating existing identifiers.
Planned (this change set): add explicit versioned target profile
`publisher_short_55_60_v1` (55–60 s inclusive) without mutating signed
profiles; add artifact-truth media QA that can validate against a 60 fps /
55–60 s target profile; fix the stale test to match the signed profile.
Blocker/decision: owner must confirm 60 fps + 55–60 s supersedes the
documented 30 fps / never-pad policy before production defaults flip; the
flip itself should be one reviewed change threading a versioned profile
through renderer, manifests and gates.

### 7. Optimise rendering for free GitHub Actions runners
Current: free runners only (ubuntu-24.04/latest), bounded 2-worker frame
parallelism, ONNX thread caps, model caches, per-stage telemetry.
Gaps: Studio encode `-preset fast -crf 18 -threads 1` is encoder-bound;
per-frame asset re-open/resize in `composite_cached_asset`; double encodes in
caption and fast-premium lanes; no scene/frame cache; no CPU/RAM/disk
preflight; only 17/146 workflows use actions/cache and 95/116 setup-python
steps lack pip cache; 14 workflows lack timeouts (two are shared-state
writers — a hang can block the publish/state queue for up to 6 h).
Planned (this change set): timeouts on all jobs lacking them; manual dispatch
on push-only render/test workflows. Follow-ups: pip caching, asset cache,
single-pass encodes, encoder A/B.

### 8. Avoid paid APIs/services/mandatory keys
Current: exemplary. ₹0 budget hard-coded, env cannot raise it; OpenAI client
triple-gated and unreachable; Gemini/Groq/OpenRouter/NVIDIA optional,
free-tier confirmation required, `:free` model enforcement, local fallbacks
(llama.cpp Qwen, procedural engines, Kokoro). Mandatory keys only for opt-in
actions (YouTube OAuth for upload; one manual review-only Gemini workflow).
Residual risk: free-tier eligibility depends on account billing configuration
outside the repo (human-process control). Planned: repo-level contract test
allowlisting `*_API_KEY` names (follow-up).

### 9. Automated rendering, FFmpeg validation, visual QA
Current: strong evidence infrastructure — renderer acceptance gate (ffprobe,
SHA-256 vs manifest, wired into caption batch), caption lane full-decodes
output, contact sheets from decoded frames hash-bound to the MP4, motion
evidence, layer/safe-area contracts.
Gaps: `output_contract.validate_output_contract` validates the renderer's
self-reported dict and defaults missing codec fields to expected values
(fail-open); Studio/fast-premium never probe or decode their output; no
black/freeze/silence/loudness detection in production paths; contact sheet
opt-in in Studio path; safe-area asserted "by construction" in fast-premium.
Planned (this change set): `astra_v2/media_qa.py` — ffprobe the actual file,
fail closed on missing fields, full-decode defect scan
(blackdetect/freezedetect/silencedetect), SHA-256, profile-based verdict, CLI.

### 10. Reliable queues, caching, retries, artifact management
Current: shared-state-writer concurrency serialization (queue: max), caption
attempt ledger committed before upload, warehouse Postgres queue with leases
and immutable receipts (but largely unwired), artifact-as-handoff with
retention discipline (125/126 uploads set retention), model caches pinned.
Gaps: V2 reservation is local-only until final persist (no retry/rebase);
corrupt V2 state silently resets to fresh (`control.read_json` → `{}`),
wiping quota/pending history; no dead-letter/TTL anywhere (a stuck `pending`
blocks all publishing; serial-journal `stopped` blocks acceptance);
preload queue is LIFO, claim-free, dormant; retries almost absent for
idempotent steps (installs/downloads) while upload non-retry is correct;
static media cache key never refreshes; 86/146 workflows lack concurrency.
Planned (this change set): fail-closed strict state read for the publisher
state file in `run.py`/`preflight.py`, fsync'd atomic state writes.
Follow-ups: port attempt-ledger durability to V2, pending TTL/DLQ, backoff,
cache-key refresh, concurrency defaults.

### 11. Preserve YouTube quota, copyright checks, publication approvals
Current: channel lock, pre-upload reservation, quota cooldown to Pacific
reset, daily caps/spacing, caption-lane signed independent authorization
(Ed25519, 2-min max age, hash-bound), platform preflight, asset-license
allowlist with provenance.
Gaps/risks: main V2 lane publishes publicly with automated gates only
(independent review disabled in workflow env) — largest divergence from
caption lane; runnable legacy uploaders (`cloud_once.py`,
`upload_run11_batch.py`, unsigned-approval `upload_manual_caption_short.py`,
`integrations/meta_youtube_upload.py`) bypass canonical gates if run with
secrets, and `cloud_once` can claim publication without verified receipt;
no quota-unit accounting (caps are attempt counts, 100/day ceiling vs ~6
uploads/day default quota economics); copyright flags are read but never set
by any producer (`copyright_safe` effectively always True); no post-upload
claim/region-restriction check; duplicate window is latest-50.
Planned: neutralize dormant publishers behind signed authorization, quota-unit
ledger keyed by Pacific date + credential alias, explicit rights attestation
fail-closed, approval parity decision (follow-ups — these touch publication
semantics and need owner decision). Nothing in this change set weakens any
existing gate.

### 12. Long-form separate until validated
Current: separation is real in canonical lane (render-only workflow, no
YouTube secrets, publisher `allow_long=False`, warehouse shorts-only,
fail-closed cadence). Long-form artifacts expire unpublished — no validated
publish path exists, which is the correct state until validated.
Gaps: inconsistent `ASTRA_LONG_ENABLED` defaults (`creative.py`/`cloud_once.py`
default '1' vs '0' elsewhere), stale workflow comment, dead long-form code in
`run.py`, `cloud_once.main()` merges long+Shorts if ever run.
Planned: align defaults to '0', dedicated signed-approval lane when validating
(follow-up).

### 13. Tests for every important change
Current: 640 test files, unittest-dominant, strong fail-closed safety tests,
curated fast-ci PR gate. Gaps: no pytest/coverage config; ~7 files import
pytest which is declared nowhere (documented full-suite command fails clean);
`astra-runtime-health.yml` runs pytest with no install step (broken); fast-ci
runs a curated subset with duplicated patterns; no full-suite job; no coverage
measurement; dependency drift (av 18.1.0 vs 18.1.1, CI hand-listed pins).
Planned (this change set): `requirements-test.txt` declaring pytest+PyYAML,
fix runtime-health to install it, tests for every change in this set.
Follow-ups: nightly full-suite job, coverage report, dedupe fast-ci.

### 14. GitHub Actions automated execution + manual dispatch
Current: 146 workflows, 131 with workflow_dispatch, path/branch filtering,
least-privilege permissions (144/146 declare), timeouts on 132/146.
Gaps: three render workflows push-only (re-render needs a commit); five
test/QA workflows lack dispatch; no composite action/reuse (boilerplate ×146,
Python 3.11/3.12 split); actions major-tag pinned only, no Dependabot;
two workflows lack `permissions:`.
Planned (this change set): dispatch on the eight safe render/test workflows
(not publish-adjacent ones), timeouts everywhere missing, Dependabot for
github-actions. Follow-up: composite setup action, SHA-pinning publish flows.

### 15. Never claim generated/published without verified artifact/receipt
Current: canonical lanes honour this (public+processed readback, hash-bound
manifests, "green workflow ≠ published" reporting). Exceptions are the dormant
legacy paths in req. 11 and self-attested output-contract passes in req. 9.
Planned (this change set): media QA gate measures the artifact itself and
returns measured facts + SHA-256; audit/reporting in this work only claims
what was locally verified.

## This change set (additive, backward-compatible)

1. `astra_v2/media_qa.py` — artifact-truth validation: ffprobe measurement,
   fail-closed profile verdicts (current production profile and explicit
   1080×1920/60 fps/55–60 s target profile), full-decode black/freeze/silence
   defect scan, SHA-256, CLI. No production default changes.
2. `publisher_short_55_60_v1` duration profile + stale-test correction.
3. Fail-closed publisher-state reading (`read_state_strict`) in V2 run/preflight
   + fsync'd atomic `write_json`.
4. Workflow reliability: job timeouts where missing, manual dispatch on safe
   render/test workflows, runtime-health test-deps fix, `requirements-test.txt`,
   Dependabot config.
5. Tests for all of the above; synthetic vertical sample rendered and validated
   through the new gate locally (facts in PR/report, not claimed as a
   production video).

## Remaining blockers / owner decisions

- 60 fps + 55–60 s vs documented 30 fps / never-pad policy (req. 6): confirm
  before flipping production defaults; cost ≈ +81% encode wall at same settings.
- Main-lane autonomous public publishing vs signed-approval parity (req. 11).
- Dormant legacy uploaders: neutralize or delete (req. 11/12) — deletion was
  out of scope for this additive set.
- Approved character reference artwork is empty (req. 4): needs human-approved
  character sheet before reference-conditioned generation can be used.
- Quota-unit ledger and copyright attestation (req. 11): design exists in
  audit; implementation touches publish semantics, schedule separately.
