# ASTRA Nine-Lane Publishing Coordinator — Design

## Current boundary

Repository protection status from the latest audit: both `main` and
`astra-caption-journal` are currently unprotected. References below to a
protected branch describe a required future precondition, not the current
repository configuration. The dry-run workflows remain read-only; no live
journal writes or publishing are enabled.

The daily batch workflow creates nine independent review packages. Each video
still requires its own signed release authorization and a successful dedicated
release-bundle run. The existing one-video publisher is intentionally one-shot:
it consumes an attempt marker before upload, confirms YouTube reports the video
as public and processed, and then reconciles the durable state and duplicate
ledger. An uncertain outcome must never be retried automatically.

## Generation batch operating limits

The scheduled review-package generator runs daily at 06:30 IST. Its nine-lane
matrix is capped at three concurrent CPU-heavy jobs (max-parallel: 3), so
all nine lanes are retained but execute in three waves. Each lane has a
55-minute job ceiling, with separate 20-minute generation and 8-minute render
timeouts. The batch is review-only; it does not publish to YouTube. The
aggregator admits originality-history updates only after all nine distinct
rendered packages pass validation and the matrix reports success. A partial or
failed batch produces a report but does not update shared originality history.

## Manifest contract added

`astra_v2.caption_lane_batch_manifest` validates a coordinator manifest with:

- Exactly the nine configured lane IDs, each appearing once.
- Nine distinct numeric source run IDs.
- Exact artifact names `astra-caption-release-bundle-{source_run_id}`.
- Explicit `execution_mode: dry_run`; any live mode is rejected.
- No signatures, approvals, tokens, upload actions, or workflow dispatch.

This is only structural validation. It does not prove a source run succeeded,
that it belongs to the dedicated release workflow, or that an artifact contains
valid signatures. The coordinator must independently verify those properties
against GitHub run metadata and run the existing full signed-bundle verifier
for every entry before any live upload.

## Dry-run coordinator implemented

`.github/workflows/astra-caption-nine-lane-coordinator.yml` now accepts the
strict manifest through manual workflow dispatch and performs a serial
validation pass only:

- Resolves every source run individually through the GitHub API and requires
  the dedicated release-bundle workflow, successful completion, the same
  repository, and the `main` branch (currently unprotected; protection is a live-mode prerequisite).
- Downloads each exact immutable release artifact into its lane-specific
  directory.
- Requires the complete signed bundle and checks
  `candidate.json.content_type` against the manifest lane.
- Invokes the existing `caption_lane_single_upload` verifier in its default
  no-upload mode for every bundle. It does not pass `--execute`, does not load
  YouTube OAuth credentials, and does not call the upload API.
- Preserves source-run identity evidence, all downloaded bundles, and the
  dry-run report as a 30-day artifact, including on failure where possible.

The dry-run coordinator additionally requires all nine signed
`caption-lane-fresh-preflight.json` snapshots to match the current
`astra-state` branch commit and each other. This catches stale evidence before
a batch is considered valid.

Important live-mode constraint: reconciling the first confirmed upload changes
durable state. The other eight bundles' original fresh-preflight evidence may
therefore become stale immediately. A future live coordinator must not blindly
publish all nine from one static manifest. It must obtain a newly signed,
independently approved fresh bundle for each next item after the preceding
reconciliation, or stop and require re-approval. It must never refresh or
manufacture signatures itself.

This is a validation coordinator, not yet a live publishing coordinator. It
does not rebase or refresh approvals, create signatures, authorize publication,
or perform state reconciliation. A failed or ambiguous bundle stops the job.

## Required coordinator sequence

1. Validate the manifest and all nine source-run identities/artifacts.
2. Verify all nine signed bundles and confirm `candidate.json.content_type`
   matches its manifest lane; also validate the sealed queue preview and its
   `caption_only_nonfiction` publisher content lane without conflating the two.
3. In dry-run mode, report readiness without contacting YouTube upload APIs.
4. If separately authorized for live execution, process entries in deterministic
   lane order, one at a time.
5. For each entry: recheck fresh state, consume its one-time authorization,
   upload once, verify public + processed readback, then reconcile both durable
   ledgers before moving to the next entry.
6. Stop immediately on any upload ambiguity, failed readback, state race,
   reconciliation error, missing artifact, or identity mismatch. Preserve
   attempt/result evidence and require manual YouTube Studio inspection.

## Serial per-item protocol gate added

`astra_v2.caption_lane_serial_gate` is a pure, fail-closed protocol validator
for the future serial coordinator. It accepts a completed lane prefix, the
next independently approved item's fresh-preflight report, the original
starting state commit, and the currently observed state commit.

It requires:
- Completed lanes to form the exact configured prefix in deterministic order.
- Every previous upload to have public + processed readback and successful
  durable-state reconciliation.
- Each reconciliation to advance the state commit and form an unbroken commit
  chain from the initial snapshot.
- The next item's preflight candidate and state commit to match the next lane
  and the current state exactly.
- Candidate and video identities not to be reused.

The returned decision explicitly sets `publication_authorized: false` and
`upload_called: false`. It is a protocol guard, not a publisher or signer.
The serial gate and its failure-path tests are included in Caption Contract CI.

## Hash-chained resumable journal

`astra_v2.caption_lane_serial_journal` adds a pure append-only journal
validator and event appender for future coordinator persistence. Each event
is sequenced and linked to the prior event hash. The validator rejects
tampered history, out-of-order lanes, duplicate upload-attempt consumption,
reconciliation before public/processed readback, and any mutation after an
item enters a stopped or reconciled terminal state.

The journal requires an explicit 40-character lowercase Git commit as
`initial_state_commit`. Its first reconciliation must start at that exact
commit; every later reconciliation must start at the prior reconciliation's
resulting commit. Validation reports both the original anchor and the latest
reconciled commit. This prevents a hash-valid journal from silently choosing an
unrelated starting state.

The event sequence models item acceptance, one-time attempt consumption,
indeterminate outcomes, public/processed confirmation, durable-state
reconciliation, and explicit stop. An indeterminate upload is terminal: the
journal cannot authorize a retry. The append helper returns a new journal
value; the caller remains responsible for secure durable persistence and
concurrency control.

This module does not sign evidence, verify external approvals, invoke the
publisher, write `astra-state`, or authorize publication. It is a resumability
and audit-integrity primitive only. Caption Contract CI now includes its tests.

Additional fail-closed checks enforce one active item at a time, halt the
entire batch after any stopped item, reject duplicate YouTube video IDs, and
require each later reconciliation's starting commit to equal the previous
reconciliation's resulting commit. These checks prevent parallel lane
acceptance and broken durable-state histories in a resumed journal.


## Immutable journal handoff contract

`astra_v2.caption_lane_serial_handoff` validates the envelope required for a
future resumable artifact handoff. It binds the journal to a successful
same-repository run on `main`, the dedicated coordinator workflow path, a
run-specific artifact name, a numeric artifact ID, the source head commit, and
a SHA-256 artifact digest. It also validates the embedded journal and its
canonical digest. The result explicitly remains non-authorizing and reports
`upload_called: false`.

This validator checks metadata consistency; it does **not** prove that the
metadata came from GitHub or that the supplied artifact bytes match the
declared digest. A workflow integration must fetch run and artifact metadata
directly from the GitHub API, download the exact artifact ID, verify its
GitHub-provided digest against the downloaded archive, validate the journal
inside it, and reject expired, deleted, or mismatched artifacts. Never trust
caller-supplied run status, artifact IDs, or digests without that independent
API readback. The handoff contract tests are included in Caption Contract CI.

## Deliberately not enabled

The per-release `workflow_run` publisher trigger has now been removed. The
single-item publisher remains available only through explicit `workflow_dispatch`;
this prevents nine independent release completions from racing to publish. The
coordinator must replace this manual-only interim state only after its complete
serial validation and reconciliation path is implemented. GitHub concurrency
alone is not a FIFO queue and is not sufficient to coordinate nine workflows.

The live execution switch remains protected and off. This design change does
not create approvals, enable uploads, or publish videos.

## GitHub-verified serial journal resume workflow

`.github/workflows/astra-caption-serial-journal-resume.yml` adds a manual-only,
read-only dry-run path for inspecting a prior coordinator journal artifact. The
operator supplies a source run ID and exact artifact ID; neither value is
trusted without independent GitHub API lookup. The workflow verifies the
source run's exact coordinator workflow path, successful conclusion, same
repository, `main` branch (currently unprotected; protection is a live-mode prerequisite), and commit identity. It then finds the
artifact by ID within that run, checks its exact run-specific name and expiry
status, downloads the ZIP by artifact ID, and compares the downloaded archive
bytes against GitHub's `sha256:<hex>` artifact digest.

`astra_v2.caption_lane_serial_artifact` performs the local archive checks:
bounded archive and expanded sizes, ZIP path traversal rejection, symlink and
encrypted-entry rejection, exactly one journal JSON file, strict JSON parsing,
and full serial-journal validation. Its regression tests cover digest mismatch,
missing/ambiguous journal files, unsafe paths, and malformed journal content.
The workflow then constructs a handoff envelope only from API-read metadata and
validated archive contents, runs the handoff validator, and preserves the
journal and verification evidence in a new 30-day artifact.

This resume workflow has only `actions: read` and `contents: read` permissions.
It does not write repository state, dispatch another workflow, create
signatures or approvals, access YouTube credentials, or call an upload API.
The journal's hash chain establishes internal continuity only; it is not
author authentication or proof of independent approval. Caption Contract CI
covers the archive validator tests. End-to-end execution against a real
coordinator artifact is still required before relying on the workflow.

## Atomic local journal persistence primitive

`astra_v2.caption_lane_serial_store` adds a local-filesystem compare-and-swap
append primitive for the hash-chained journal. It acquires an exclusive
sibling lock, verifies the caller's expected canonical journal digest, validates
the requested next event, writes a same-directory temporary file, fsyncs the
file, atomically replaces the journal, and fsyncs the containing directory.
A stale digest or existing lock fails closed without changing journal history.
A lock left by a crashed process is not automatically removed.

This is deliberately **not** a distributed lock or durable cross-run GitHub
store. It is suitable only for cooperating writers in one trusted workspace.
GitHub Actions artifacts are immutable snapshots, not a shared transactional
database; this primitive does not make separate workflow runs mutually
exclusive. A future coordinator still needs a protected durable backend with
atomic compare-and-swap semantics before it can safely resume across runs.
The module never invokes YouTube, changes ASTRA state, signs evidence, or
authorizes publication. Caption Contract CI covers its success and failure paths.

## Serial reconciliation proof gate

`astra_v2.caption_lane_serial_reconciliation` validates the handoff from the
existing one-video reconciliation command to the serial journal. It requires
the consumed one-time attempt record, a confirmed public + processed upload
result, matching attempt/candidate/channel identities, and matching video
history in both the v2 state snapshot and duplicate-protection snapshot. It
also requires a real state commit advance and returns only the fields needed
for a `state_reconciliation_confirmed` journal event.

This is a pure proof gate: it does not read files, create Git commits, mutate
either ledger, append journal events, upload videos, or authorize publication.
The workflow integration must still obtain trusted post-reconciliation
snapshots and commit IDs before calling it. Caption Contract CI covers
missing-ledger, private-upload, identity-mismatch and non-advancing-commit
failure cases.

## GitHub ref compare-and-swap journal backend contract

`astra_v2.caption_lane_github_cas` defines the cross-run persistence transaction
against a dedicated `astra-caption-journal` branch and a single
`serial-journal.json` document. A writer must read the current branch ref,
verify the caller's expected ref SHA and canonical journal digest, create a
new blob/tree/commit whose **only parent is the observed ref commit**, and
advance the branch with a non-forced ref update. GitHub's fast-forward check
is the compare-and-swap: if another run advances the ref first, the stale
writer's update must fail. The operation must not retry by rebasing or force
pushing; it must reread and revalidate the full journal before a new attempt.

The module is an adapter contract with mocked concurrency tests, not yet a
GitHub API client or an enabled workflow. It deliberately does not grant
`contents: write`, create the branch, or run against GitHub. A future
integration must implement the adapter with narrowly scoped Git Database API
calls, protect the journal branch, require the exact repository and branch,
verify every API response, and preserve immutable commits. It must never write
to `astra-state` through this journal backend. Until that integration and its
end-to-end race tests exist, cross-run journal persistence remains pending.

### GitHub CLI adapter implementation

`GitHubCLIAdapter` now implements the Git Database API contract through the
authenticated `gh api` client. It pins the repository, journal branch and
journal path; validates response shapes and Git object SHAs; reads the journal
at the observed commit; creates a blob, replacement tree and single-parent
commit; and PATCHes the branch ref with `force: false`. It verifies journal content responses identify the exact `serial-journal.json`
file and are base64-encoded file content; commit reads return the requested
commit SHA, tree creation returns exactly the intended journal path/blob/mode/type,
and commit creation returns exactly one parent equal to the observed ref SHA. Malformed or
unexpected API response metadata fails closed. The adapter rejects other
repositories, branches, paths, and forced updates.

The adapter and CAS orchestration are unit-tested with mocked API responses.
They have **not** yet been run against a live journal branch. The branch has
not been created or protected, and no workflow currently receives
`contents: write` for this purpose. Before production integration, create and
protect the dedicated journal branch, validate repository rules, use a
least-privilege workflow token, and perform a controlled non-production
read/write/readback test. Keep the write token out of video-generation and
upload jobs.

The GitHub CAS append now performs a post-write readback: after the non-forced
ref update it re-reads the branch head, requires it to equal the new commit,
then fetches the journal at that commit and compares its canonical digest with
the intended journal. A moved ref or mismatched journal is a hard failure;
the caller must inspect current state and must not retry the same event
automatically. Unit tests cover both readback failure modes.


## Journal branch protection prerequisite

The dedicated `astra-caption-journal` branch has been initialized with an
empty, validated genesis journal. The GitHub API currently reports
`protected: false`, and the connected GitHub App cannot read the branch
protection endpoint. Do not grant any workflow `contents: write` permission
until a repository owner configures and verifies protection.

In GitHub repository Settings → Branches (or Rules → Rulesets), create a rule
targeting only `astra-caption-journal` with these minimum protections:

- Block force pushes.
- Block branch deletion.
- Require a pull request before merging, with at least one approval if another
  reviewer is available.
- Require the ASTRA Caption Contract Tests status check before merging.
- Do not allow bypass for GitHub Actions or ordinary maintainers; keep any
  administrator bypass explicit and tightly controlled.

After saving, verify the branch protection/ruleset API reports the intended
rules and verify a normal non-forced compare-and-swap update is still allowed
for the authorized journal writer. The current connected GitHub integration
does not expose repository administration writes, so this configuration must
be completed by an authorized owner in GitHub's UI.

The CAS writer now independently calls the GitHub branch-protection endpoint before reading the journal or constructing Git objects. It requires pull-request reviews, force-push disabled, deletion disabled, and the `caption-contracts` required status check. A 403/404/API error or incomplete policy blocks the append before any write operation. This runtime check is defense in depth; it does not replace owner-side configuration and verification.\n\nUntil verified, the coordinator remains read-only. The dry-run workflow checks
journal integrity and branch stability; it does not append events or change
branch permissions. This protection prerequisite is independent of the
per-video signed approvals and does not authorize public uploads.


## Disabled-by-default journal append command

`astra_v2.caption_lane_github_journal_append` provides a controlled entry
point for a future serial coordinator. It reads the current journal and
validates the proposed next event. Its default mode is `dry_run`: it emits
the proposed event count and digest without creating Git objects or moving a
branch ref.

Persistence requires both the explicit `--write` command-line switch and
`ASTRA_SERIAL_JOURNAL_WRITE=1`. The write path then delegates to the GitHub
CAS adapter, which independently fetches and validates branch protection,
checks the expected ref and journal digest, creates a single-parent commit,
advances the ref with `force=false`, and verifies exact readback. Any missing
permission, absent protection, stale ref, or mismatch fails closed.

The command is not yet invoked by the nine-lane coordinator workflow. The
workflow retains read-only permissions; no workflow secret enables the write
gate. This wrapper records protocol events only and never authorizes or
performs a YouTube upload. Public publishing still requires the independent
per-video signed approvals and the separately controlled publisher gate.


## Coordinator next-item planning

After all nine source runs, signed bundles, and fresh state snapshots pass
validation, the dry-run coordinator now reads the journal snapshot captured by
the read-only journal verifier and builds a deterministic next-item plan from
the nine candidate IDs. The planner may propose only the first uncompleted
lane. If an item is already active, it reports that the item must be resumed;
if an item is stopped, it blocks; if all nine lanes are reconciled, it reports
completion. It never queues nine simultaneous acceptances.

The resulting `serial-next-item-plan.json` is preserved with coordinator
evidence. This is a local plan only: no journal branch update, state-ledger
mutation, YouTube credential, or upload occurs. The next live-system step
remains gated on branch protection, signed per-item approvals, and explicit
publication authorization.


## Critical journal protection / writer compatibility blocker

The current `GitHubCLIAdapter` appends by creating a commit and moving
`refs/heads/astra-caption-journal` directly with a non-forced GitHub ref
update. The runtime policy guard also requires pull-request reviews and the
`caption-contracts` status check. A branch rule that requires PR review
normally rejects direct ref updates, including this CAS writer. Therefore the
current adapter and the proposed PR-required branch policy are not yet
compatible. Do not configure the branch with required PR reviews and then
assume the direct CAS writer will work; do not weaken protections or add a
broad Actions bypass to make it work.

Before granting any workflow write permission, choose and implement one
explicit architecture:

1. **Review-gated journal PRs (safest default):** the writer creates a
   short-lived journal branch and a PR against `astra-caption-journal`.
   Contract CI validates the journal transition; a human reviewer approves
   and merges it. The coordinator must pause and resume after merge readback.
   This preserves review requirements but adds human approval latency and
   means the current direct-ref CAS append path must be replaced by a PR
   transaction.

2. **Dedicated journal-writer GitHub App:** only if the repository owner
   explicitly accepts a narrowly scoped bot exception. Configure a ruleset
   bypass for that exact App identity, while retaining force-push and deletion
   restrictions and all applicable status checks. The App must have only the
   minimum contents permission on this repository; generation and upload jobs
   must never receive its token. This requires owner-side administration and
   an end-to-end protected-branch test. A general `GITHUB_TOKEN` or broad
   Actions bypass is not an acceptable substitute.

Until one architecture is selected, implemented, and tested against the real
protected branch, keep the coordinator `contents: read`, the append command
dry-run-only, and all publication gates disabled. Unit tests of mocked CAS
responses do not establish that GitHub will accept the update under the
configured branch rules.


## Review-gated journal PR proposal foundation

`astra_v2.caption_lane_github_journal_pr` now validates one journal event
against the current journal and produces deterministic PR proposal material:
the expected protected-base SHA, short-lived head branch name, title/body,
canonical before/after digests, and exact serialized journal content. It is
pure and performs no GitHub writes, branch creation, or PR creation.

Caption Contract CI tests valid proposals, deterministic identity, invalid
base SHA, malformed fields, and illegal journal transitions. This is only the
proposal builder. A future workflow still needs to create the head branch and
commit, open the PR, wait for required review and CI, and after merge verify
the protected base branch contains the exact proposed journal digest. It must
stop on stale base, conflicting PR, changed head, failed checks, or mismatch;
it must never bypass branch protection. Until that workflow and real protected
branch test exist, the direct-ref CAS writer remains incompatible with
PR-required protection and must not be enabled.


## Journal PR diff validation gate

`astra_v2.caption_lane_github_journal_pr_validate` adds a read-only validator
for a proposed journal PR. It requires the exact expected base commit to still
match, the exact proposal branch naming format, only
`serial-journal.json` to change, the genesis anchor to remain unchanged, and
the proposed event list to preserve every base event byte-for-byte in parsed
form with exactly one valid hash-chained event appended. It returns before
and after canonical digests and the appended event, while explicitly keeping
publication and upload flags false.

This is a pure validator and CI test, not an actual GitHub PR workflow. It
does not create branches or PRs, approve or merge PRs, or verify that a
reviewer is independent. A future PR workflow must run this validator using
the actual GitHub base SHA, fetch base and head journal content from Git,
and require human review plus the protected-branch status check. It must
re-read the base branch after merge and compare the exact proposed digest.


## Post-merge journal verification

`astra_v2.caption_lane_github_journal_merge` is a pure verifier for the
readback stage after a journal PR is merged. It requires a closed-and-merged
PR targeting the dedicated journal branch, the exact expected proposal head
SHA, a valid merge commit SHA, and a valid observed base ref SHA. It validates
the post-merge journal and compares its canonical digest to the digest
calculated before PR creation. A mismatch is a hard failure. This receipt
confirms only the journal merge/readback; it does not prove review quality,
branch protection configuration, or publication authorization, and it never
calls the upload path.


## Journal PR review and CI evidence gate

`astra_v2.caption_lane_github_journal_evidence` adds a pure, read-only
evidence gate layered over the post-merge verifier. It requires the expected
PR author and head repository, at least one non-bot reviewer distinct from the
author whose `APPROVED` review names the exact current head SHA, and a
successful `caption-contracts` check run tied to that same SHA. It then
reuses the post-merge journal digest verifier. Self-approvals, bot approvals,
stale approvals, wrong-repository heads, and checks from another commit are
rejected.

The module consumes snapshots; it does not fetch them from GitHub or prove
that the snapshots are authentic. A future read-only workflow must collect
PR metadata, review records, check-run records, and post-merge base content
from GitHub's API with narrowly scoped read permissions, then pass those
snapshots into this gate. The gate confirms review/CI evidence and journal
readback only. It does not create or merge PRs, change branch protection,
authorize publication, or call the uploader.


## Read-only journal PR evidence collector

`.github/workflows/astra-caption-journal-pr-evidence.yml` is a manual-only,
read-only collector. The operator supplies the merged PR number, expected
author login, exact proposal head SHA, and expected proposed journal digest.
The workflow fetches the PR snapshot, complete review history, check runs for
the exact head SHA, and the current protected journal branch plus journal
file. It then invokes the pure evidence gate and stores a receipt artifact.

The workflow token is limited to `contents: read`, `pull-requests: read`,
and `checks: read`. It has no branch, PR, review, merge, or publishing write
permissions. The validator uses the latest review decision per reviewer;
a later changes-requested or dismissed review supersedes an earlier approval.
The reviewer must be independent of the PR author, non-bot, and approve the
exact expected head commit. A successful `caption-contracts` check must also
refer to that exact SHA.

This collector has not been run against a real merged journal PR. Its
successful CI tests validate the workflow contract and pure logic, not
actual branch protection, PR approval configuration, or publication. The
collector only emits evidence; it does not authorize or trigger uploads.


The evidence gate also evaluates only the latest `caption-contracts` run
for the exact expected head SHA. A later failed or cancelled rerun therefore
overrides an earlier successful run; historical success cannot mask a
subsequent failure. The collector records check-run start timestamps for this
ordering.


The evidence collector verifies the dedicated branch's live
`protected` flag using the read-only branch endpoint and fails closed if
the branch is not marked protected. Its workflow token has no repository
Administration permission, so it cannot inspect the detailed protection
configuration. It does not claim to verify the required approval count,
stale-review dismissal, strict required checks, force-push restriction, or
branch-deletion restriction.

The current repository observation reports
`astra-caption-journal` as unprotected, with no rulesets, and no real
journal PR exists. A repository administrator must configure and independently
verify the detailed protections in GitHub's branch/ruleset settings before
any PR-based journal write workflow is considered. The read-only evidence
collector must then be exercised against a real merged PR; passing unit and
workflow-contract tests alone is not an operational evidence receipt.

## Journal PR diff validation workflows

`.github/workflows/astra-caption-journal-pr-validate.yml` is a manual,
read-only operator workflow for an open journal proposal PR. It requires the
PR number and the exact expected base commit SHA, fetches the actual base and
head journal snapshots plus the complete changed-file list, and invokes
`validate_journal_pr_change`. It emits a receipt only when the proposal is
exactly one valid hash-chained event appended to the unchanged base history.
The workflow has read-only repository and pull-request permissions; it does
not create, approve, merge, or publish.

`.github/workflows/astra-caption-journal-pr-guard.yml` performs the same
validation automatically for pull requests targeting
`astra-caption-journal` that modify the journal file. It checks the expected
base SHA recorded in the proposal body against the live PR base, fetches
journal content at the exact base and head SHAs, and rejects extra changed
paths, rewritten history, stale bases, or more than one appended event.
It stores a validation receipt as a workflow artifact. It also has read-only
permissions and cannot merge or publish.

Both workflows are protected by static workflow-contract tests in the
caption-contract CI suite. Their CI success validates the workflow definitions
and local validator tests; it does not constitute a real PR validation receipt.
No real journal PR has been created or exercised. The dedicated journal branch
remains unprotected, so no journal PR write workflow should be used until a
repository administrator configures and independently verifies the required
branch protections described above.


## Cross-lane topic-overlap diagnostics

The caption batch aggregator now computes an advisory Jaccard similarity
comparison across verified candidate premises from different required lanes.
Pairs at or above the current 0.55 token-overlap threshold are listed in
`cross_lane_similarity_diagnostics` in the batch report, with both lane IDs,
candidate IDs, titles, score, and an explicit human-review recommendation.
Same-lane pairs are excluded. The diagnostic is not a semantic model and may
miss paraphrases or flag broad shared vocabulary; it is a triage aid only.
It never rejects candidates, changes originality history, changes approval or
production flags, or authorizes publication. Exact duplicate/history checks
remain separate. Tests cover cross-lane matches, same-lane exclusion, unrelated
premises, and invalid thresholds.
