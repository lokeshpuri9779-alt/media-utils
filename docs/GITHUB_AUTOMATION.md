# GitHub Automation Runbook — everything automated within GitHub

Owner mandate (2027-01-01): all long videos + Shorts uploaded and
continuously improved, ₹0 free runners, no manual work except genuine
decisions/consent. Automation produces **review packages**; publishing
stays behind signed authorisation, quota, copyright and originality
gates. Nothing here auto-merges or bypasses approvals.

## Daily/weekly schedule (IST; GitHub cron is UTC, may be delayed)

| IST | Workflow | What it does | Output |
|---|---|---|---|
| 00:15 | `astra-analytics-feedback` | Analytics health from `astra-state`; YPP pace only from verified numbers | summary artifact |
| 06:00 | `astra-portfolio-nine-lane-plan` | 11-pillar portfolio week + nine-lane day rotation (money/trending retired) | day plan artifact |
| 07:00 / 13:00 / 16:00 | `astra-parallel-caption-batch` | Nine-lane planned rotation, 3 lanes/run, 9 review packages/day | review packages |
| 07:05 / 19:05 | `astra-v2-longform` | Long-form preload render; publisher consumes verified long artifact when 12h cadence due | preload artifact |
| 08:00 Mon/Wed/Fri | `astra-banyan-episode-render` | Banyan episode: Kokoro narration on runner (fail-closed, no placeholder), rigs, palette v2, captions, −14 LUFS, media QA, thumbnail A/B/C, originality fingerprint | episode review package |
| 09:00 Fri | `astra-longform-compile-plan` | Banyan season compile plan, chapters, original-value gate | compile plan artifact |
| 09:30 | `astra-supply-replenishment` | Supply health vs durable state; author-batch request below low-water (14), critical ≤4, buffer target 30 | decision artifact |
| every 5 min | `astra-v2-publish-queue-check` | Existing autonomy queue check; wakes publisher when due/spacing/quota allow | verified upload receipts in `astra-state` |

Publish windows: India prime 16:00–18:00 and 19:00–21:00 IST. Renders
are scheduled ahead of prime with review headroom.

## Code map

- `astra_v2/github_automation.py` — schedule table, fail-closed review
  manifest, Banyan package plan, combined day plan, supply decision,
  analytics summary, long-form plan, CI gate evaluation (reports
  merge-ready; never merges). CLI subcommands mirror workflow steps.
- `astra_v2/banyan_episode_render.py` — runner render: Kokoro
  `af_heart` narration timed to captions, music ducking, two-pass
  loudnorm −14 LUFS/−1.5 dBTP/48 kHz, SRT sidecar, thumbnail A/B/C,
  media QA profile `shorts_volume_1080x1920_30fps_45_60_v1`, manifest.
  `--allow-placeholder` exists for local proof only and is never set in
  workflows.
- Existing lanes reused, not duplicated: `content_portfolio`,
  `nine_lane_planner` (+ supply bridge), `backwards_banyan`,
  `thumbnail_system` (palette v2), `colour_script`, `animation_engine`
  rigs, `longform_compile`, `story_supply_health`, `media_qa`,
  `originality_gate`, `audio_master/mix`, `narration_text`.

## Safeguards (unchanged)

- Every artifact manifest: `approved=false`,
  `publisher_eligible=false`, `review_required=true`, pending gates
  listed (media QA, originality, copyright attestation, packaging QA,
  signed authorisation, quota).
- Workflows: `permissions: contents: read`, concurrency groups,
  timeouts, pip cache, pinned requirements, schedule runs only on
  `main`, manual dispatch for review renders.
- No secrets are read/printed by new workflows. Analytics scope
  (`yt-analytics.readonly`) remains an owner-consent item; until fixed,
  summaries report the failure class instead of inventing pace.
- CI/merge: owner approved merge-when-green for PR #1697.
  `ci_gate()` only reports; merging is performed by the evolution loop
  after verifying all checks green, never by a workflow in this set.

## Manual dispatch

Actions tab → workflow → Run workflow. Banyan render accepts an
episode index (0 = pilot). Dispatch on a branch renders a review
package only; it cannot publish.

## Failure playbook

- Kokoro cache/model failure → Banyan render fails closed (no
  placeholder voice ships). Re-run after cache warm; checksum mismatch
  means do not bypass — investigate the asset.
- Supply critical → author-batch request artifact; evolution loop
  authors originals, unreviewed drafts are never auto-promoted.
- Analytics `awaiting_scope`/`api_disabled` → owner re-authorisation
  per `ANALYTICS_TOKEN_GUIDE.md`; learning stays paused, publishing
  continues.
- Long-form skip `no_eligible_long_episode` → sourced supply gap;
  Banyan compile supply is the follow-on lever, fail-closed by design.
