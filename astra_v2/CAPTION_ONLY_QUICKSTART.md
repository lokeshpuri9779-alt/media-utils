# ASTRA GitHub-native multi-format Shorts pipeline

ASTRA's caption-only path runs on GitHub-hosted Actions. The cinematic renderer produces full-screen 9:16 moving visuals with subtle, phrase-synchronized floating captions and narration. It is not a static caption card or permanent lower-third. Gemini-backed fiction generation is an optional lane; the local Qwen path remains available and is not replaced.

## Workflows

- **ASTRA Parallel Caption Shorts Batch** — 3 scheduled batch starts per day (07:00/13:00/16:00 IST), and can also be started manually. Each run renders a 3-lane slice of the evidence-weighted planned rotation (`astra_v2/nine_lane_planner.py`, 9 review packages/day across brain puzzle, science, India GK, mystery, geography, psychology and what-if; money/business and trending are retired from rotation) on separate runners and aggregates the review packages after rendering. GitHub Actions can still delay scheduled events; verify actual schedule runs and planned-lane artifacts before claiming operational reliability. Ranked packages reach the publisher only via the supply bridge queue (`astra_v2/nine_lane_supply_bridge.py`), which queues for the signed authorisation chain and never approves or publishes.
- **ASTRA Single-Lane Diagnostic** — manually tests one lane end-to-end without writing story history or publishing.
- **ASTRA Local Story to Caption Short** — manually generates one selected direction and renders a review artifact.
- **ASTRA Caption-only Render** — renders an existing review candidate from `queue/pending/`.
- **ASTRA Caption Short Generate + Review Render** — manually generates one Gemini-backed seven-scene fiction candidate, renders the cinematic caption-only MP4, and uploads a review-only artifact. It requires `GEMINI_API_KEY` and does not publish.
- **ASTRA Approved Caption Short Review Render** — accepts the exact generation run ID and candidate ID plus a human review decision. It can render an approved-for-review candidate, but cannot approve production or publish.

The caption inference workflows share one concurrency group to prevent overlapping model runs and competing writes to the shared originality history. Generation and rendering commands have hard time limits. A timeout fails the run safely; it does not trigger publishing.

## Generation and validation

The pinned Qwen3-4B Q4_K_M model remains available locally on the GitHub Actions CPU runner for its multi-format generation path. The separate fiction workflow uses the configured Gemini model when `GEMINI_API_KEY` is present; Gemini is retained rather than replaced. Neither route grants production approval or publishing permission.

The generator adapts structure to the content direction:
- Puzzles use challenge, thinking pause, answer, and explanation.
- Facts and explainers use curiosity hook, surprising fact, explanation, and why it matters.
- Quizzes use quiz hook, question/options, answer reveal, and explanation.
- News uses news hook, what changed, context, and why it matters.
- Original fiction uses a seven-beat story arc.

The narration has no fixed total word-count target; it should fit the idea naturally without filler. The rendered MP4 duration is measured for synchronization and metadata consistency, but there is no fixed publishing duration band. Validation rejects incorrect role order, generic CTAs, repeated lines, selected cliché endings, and topics too similar to recent ASTRA content. Validation does not prove factual accuracy, originality in the legal sense, or audience performance.

Candidates are explicitly marked `approved: false`, `production_ready: false`, and `published: false`. The renderer refuses candidates without those explicit review-only flags and validates the expected scene-role sequence.

## Human-authorized render of a generated fiction candidate

After the generation workflow has run successfully, inspect its candidate and review packet. Use **ASTRA Approved Caption Short Review Render** with the exact generation run ID and candidate ID from that artifact. Choose `approve_for_review_render` only after inspecting the candidate and packet, and provide a meaningful reviewer attestation; choose `reject` to record rejection without rendering.

The workflow downloads the artifact from that exact run, verifies the candidate identity and SHA-256 against both the review packet and one-item review queue, and checks that all approval/publication flags remain false. Only then does it render the caption-only MP4 and upload a review artifact. The dispatch actor, decision, attestation, source run and candidate hash are recorded in a decision receipt. This is permission to create a review render only; it does not approve production, commit to `queue/pending/`, schedule, upload to YouTube or publish. Production editorial approval and all existing publisher gates remain separate.

## Offline full-video review signature

The signer is an optional local reviewer tool, not a GitHub Actions step. Download the review-only artifact and extract it without changing its files. The independent reviewer must watch/listen to the complete MP4 and inspect caption synchronization/readability before signing.

Keep the Ed25519 private key on the reviewer's own machine; never commit it, upload it as an Actions artifact, or place it in producer workflow secrets. The trusted public key is the Base64-encoded 32-byte raw Ed25519 public key, provisioned separately to the verifier.

After reviewing the entire MP4, run:

```bash
python -m astra_v2.caption_review_signoff \
  --bundle ./extracted-review-bundle \
  --private-key ./reviewer-private.pem \
  --trusted-public-key ./trusted-reviewer-public.b64 \
  --reviewer-id reviewer-01 \
  --confirm-full-video-reviewed
```

The signer writes `review-decision.json` once, refuses to overwrite an existing receipt, verifies the signature against the exact candidate, MP4 and caption-sidecar hashes, and fails closed on mismatched keys or approval flags. Its result is only `eligible_for_production_review`; it keeps `production_approved`, `publisher_eligible`, and `published` false. A signature does not trigger a workflow, queue insertion, upload, or publication.

After the independent signature verifies, create a separate editorial handoff packet:

```bash
python -m astra_v2.caption_production_review_packet \
  --bundle ./extracted-review-bundle \
  --trusted-public-key ./trusted-reviewer-public.b64
```

This re-verifies the signed files and creates `production-review-packet.json` with a pending editorial checklist. Important: the current nine-lane generation workflow does not collect or require source packs. The local generator accepts optional source context, but it does not independently verify the truth of factual claims or reject a factual-lane candidate merely because sources are absent. Its prompts instruct the model not to invent real-world proof and to label speculative scenarios, but those are generation instructions, not a factuality guarantee. Treat GK, science, geography and psychology claims as unverified (money/business and trending lanes are retired from rotation) until a human reviewer checks them against reliable sources. A source pack, when supplied, is context for review and generation; it does not replace independent full-video review, second-person editorial review, audiovisual QA, production approval or publisher release checks. This handoff does not change candidate approval flags, write to the publisher queue, or authorize an upload.

A second person can record the editorial decision with a separate Ed25519 key. The editorial reviewer must not be the same person who signed the full-video review. Create a checklist JSON using the exact fields in the packet; each applicable item must be `true`, while an item marked `not_applicable` in the packet must remain `not_applicable`.

```json
{
  "content_accuracy": true,
  "claim_and_source_verification": "not_applicable",
  "title_and_description": true,
  "audience_and_policy_suitability": true,
  "audio_and_caption_readability": true,
  "rights_and_originality": true
}
```

Then sign the editorial review with the second person's private key and matching trusted public key:

```bash
python -m astra_v2.caption_editorial_signoff \
  --bundle ./extracted-review-bundle \
  --independent-public-key ./trusted-video-reviewer-public.b64 \
  --editorial-private-key ./editorial-reviewer-private.pem \
  --editorial-public-key ./trusted-editorial-reviewer-public.b64 \
  --reviewer-id editor-01 \
  --checklist ./editorial-checklist.json
```

The signed editorial decision is still not publisher approval: all production and publication flags remain false. Human editorial review still checks the exact candidate and media hashes, content framing, suitability and rights.

## Separate audiovisual QA and admission receipt

After the independent video review and second-person editorial signature, a separate audiovisual QA reviewer must create an approval record in the trusted, access-controlled QA registry used by ASTRA's existing `warehouse_qa_evidence` verifier. The QA record must bind the exact candidate ID, video SHA-256, and the SHA-256 digest of the signed editorial record. It must include an independent reviewer identity, a meaningful review note, and an `approve` decision. Do not store this trusted registry inside the producer's downloadable bundle.

Once the trusted QA registry contains that record, verify all three stages and create a non-publishable admission receipt:

```bash
python -m astra_v2.caption_admission_contract \
  --bundle ./extracted-review-bundle \
  --independent-public-key ./trusted-video-reviewer-public.b64 \
  --editorial-public-key ./trusted-editorial-reviewer-public.b64 \
  --qa-registry ./trusted-av-qa-registry.json
```

The verifier rechecks the full-video signature, verifies the second person's editorial signature, and delegates exact MP4 inspection and QA evidence binding to the existing audiovisual QA verifier. It writes `caption-admission-receipt.json` once. The receipt means only `eligible_for_production_adapter_review`; `production_approved`, `production_ready`, `publisher_eligible`, `published`, and `queue_written` remain false. A future, separately reviewed adapter must still map this evidence into the publisher's accepted candidate/package schema and pass every existing duplicate, history, quality, daily-cap, spacing, and final-upload gate.

## Factual and timely content

Facts and GK remain AI-generated drafts. Human verification is required before approval. Current news and trending topics use RSS headlines as leads; they are not independent fact-checking. The source links must be opened and claims verified before publishing. If feeds fail or return too few usable sources, the run stops rather than inventing a news script.

## Duration profiles

The caption-only publisher path has no fixed minimum or maximum duration. The
`publisher_any_duration_v1` profile accepts any positive, finite rendered
duration. Caption timing must still match the actual audio/video duration, and
all captions must remain synchronized and readable.

Existing review artifacts retain their original duration-profile metadata for
backward compatibility. New parallel-batch and single-lane diagnostic runs use
the unrestricted profile by default. Duration does not grant production
approval, publisher eligibility, queue access, upload authority or publication.


## Review artifacts

- `candidate.json` — generated story candidate
- `rayvan-short.mp4` — narration with synchronized captions
- `rayvan-short.captions.json` — phrase timing manifest
- `rayvan-short.review.json` — review report
- `sources.json` — source leads for news/trending lanes

The output is for human review only. No workflow in this caption-only path uploads or publishes to YouTube. The separate YouTube publisher is a different, manually invoked workflow and is not part of this pipeline.

## Known limitations

- The 4B model is a practical CPU-runner starting point, not a frontier writing model.
- A green contract-test workflow proves software contracts, not that the model will produce a strong story on every attempt.
- Audio duration is checked after synthesis; a script can pass text validation and still fail the render-duration gate.
- GitHub runner capacity, cache quotas, artifact retention, and model download times can affect throughput.
- Actual audience performance must be calibrated from retention and engagement data after reviewed videos are published by an authorized operator.


### Caption publisher adapter preview (review-only)

After the signed video review, signed editorial decision, and independent audiovisual QA
have produced `caption-admission-receipt.json`, the adapter preview can verify the
evidence again and record the proposed field mapping:

```bash
python -m astra_v2.caption_publisher_adapter_preview \
  --bundle ./extracted-review-bundle \
  --independent-public-key ./trusted-video-reviewer-public.b64 \
  --editorial-public-key ./trusted-editorial-reviewer-public.b64 \
  --qa-registry ./trusted-qa-registry.json
```

The output is `caption-adapter-preview.json`. It is not a publisher candidate,
does not write queue state, and keeps all production/publisher/publication flags
false. It explicitly records that separate production approval and publisher
integration are still required. Do not copy the preview into a Studio preload
artifact or production queue.


## Fourth-person production approval (still not a publisher release)

After the signed video review, signed editorial decision, independent audiovisual QA,
admission receipt and adapter preview exist, a fourth person can sign a production
approval-for-integration-review receipt. This person must be distinct from all three
previous reviewers. The production reviewer must independently recheck the exact
candidate, video and captions, fiction labeling/content framing and rights, audience/policy fit, duplicate
history, and current upload limits/schedule.

Create a checklist JSON with all six fields set to `true`:

```json
{
  "candidate_and_metadata_rechecked": true,
  "video_and_caption_render_rechecked": true,
  "facts_sources_and_rights_rechecked": true,
  "audience_policy_and_brand_suitability_rechecked": true,
  "duplicate_and_publication_history_reviewed": true,
  "upload_limits_and_schedule_reviewed": true
}
```

Keep the fourth person's Ed25519 private key offline and its trusted public key
provisioned separately. Then run:

```bash
python -m astra_v2.caption_production_approval \
  --bundle ./extracted-review-bundle \
  --independent-public-key ./trusted-video-reviewer-public.b64 \
  --editorial-public-key ./trusted-editorial-reviewer-public.b64 \
  --qa-registry ./trusted-av-qa-registry.signed.json \
  --qa-public-key ./trusted-av-qa-reviewer-public.b64 \
  --production-private-key ./production-reviewer-private.pem \
  --production-public-key ./trusted-production-reviewer-public.b64 \
  --production-reviewer-id production-01 \
  --checklist ./production-checklist.json
```

The signer rechecks all three prior review stages and the exact QA evidence, then signs
the hashes of the candidate, MP4, captions, editorial packet, editorial decision,
admission receipt and adapter preview. It rejects reviewer-role collisions and
writes `production-approval.json` once. Its meaning is only production approval
for a future integration review. It deliberately keeps `production_approved`,
`production_ready`, `publisher_eligible`, `queue_written` and `published` false.
A separate signature-verification and publisher integration stage is still required;
this tool does not enqueue or upload anything.

The verified production-integration receipt derives a caption-QA summary from
the authenticated caption sidecar and independently verified full-video and
audiovisual QA evidence. Whole-video caption coverage and source-scene text
coverage are separate claims: the sidecar records phrase/word coverage and,
when the renderer receives source-scene narration rows, preserves each
caption's `scene_index` and `scene_id` and verifies exact ordered word
coverage for every spoken source scene. Production approval additionally
requires the independently signed audiovisual QA registry to attest
`scene_coverage_complete: true` with a matching `scene_count`. This proves
source-scene text mapping only; caption timing is character-weighted
estimation, not forced audio alignment, and independent review of the rendered
MP4 remains mandatory.

### Signing the audiovisual QA registry

The QA reviewer/custodian must sign the exact registry record offline after the
independent audiovisual review is complete. The producer must not create or alter
the verdict. The signed envelope has schema `astra.qa.registry.signed.v1` and
contains the complete `astra.qa.registry.v1` record plus an Ed25519 signature.
Provision the QA reviewer's raw Ed25519 public key (base64) out-of-band.

Example for the authorized QA custodian, after creating the registry record:

```python
from pathlib import Path
import json
from astra_v2.warehouse_qa_evidence import sign_qa_registry

record = json.loads(Path("qa-registry-record.json").read_text())
signed = sign_qa_registry(
    record,
    "qa-reviewer-private.pem",
    Path("trusted-qa-reviewer-public.b64").read_text().strip(),
)
Path("trusted-av-qa-registry.signed.json").write_text(
    json.dumps(signed, sort_keys=True, indent=2) + "\\n"
)
```

The signer checks that the private key is Ed25519, has restrictive file permissions,
and matches the separately provisioned trusted public key. The production approval
stage verifies this signature before accepting the QA verdict. Unsigned registries
remain usable only by legacy generic QA code; they are rejected by this caption
production approval stage.


### Read-only publisher compatibility audit

After the fourth-person integration-review receipt is signed, run
`python -m astra_v2.caption_publisher_compatibility_audit` only through a
reviewed local invocation with the same trusted keys used by the verifier.
The audit is intentionally non-publishable: it reports the actual publisher
contract gaps without creating a publisher candidate or touching queue/history.

The current publisher contract accepts any positive, finite media duration;
there is no fixed 50–60 second requirement. Caption duration profiles still
apply to generation, rendering and signed review handoff, but duration alone
does not grant publisher eligibility.

The non-fiction caption route is already implemented as a separate, fail-closed
one-shot release path: it has a queue preview, fresh durable-state admission,
signed platform preflight, a queue-write preview, separate release and
single-upload authorizations, and a one-upload executor. The queue-write
preview is not a persistent queue write; a persistent queue writer remains
unimplemented. The existing Studio preload and fiction-only publisher review
routes must not be weakened or relabelled to admit caption-only media.

The evidence-to-projection handoff now returns a caption_qa summary from the
verified production-approval receipt. The summary is explicitly scoped to
whole_video_caption_track and is backed by the signed caption sidecar plus
independent full-video and audiovisual QA. The compatibility audit maps that
verified evidence into the proposed publisher projection without treating it
as scene-level proof.

The renderer synthesizes one continuous narration performance while preserving
source-scene identity on each caption row. The compatibility audit verifies
that those rows reproduce each source scene's exact words in order and that
the signed audiovisual QA registry independently attests matching scene
coverage. A missing mapping, mismatched scene count, reordered caption row, or
missing independent attestation remains a blocker. Scene mapping does not
prove forced audio alignment: caption timestamps remain estimated, and the
rendered MP4 still requires independent full-video and audiovisual review.
The compatibility audit remains non-authorizing and never promotes or publishes
a candidate.
No sidecar claim alone substitutes for independent review of the rendered MP4.
