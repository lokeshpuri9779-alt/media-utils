# Nine-lane planner

Status found 2027-01-01: `astra-parallel-caption-batch.yml` schedules 90
batch starts/UTC day, each fanning out all nine lanes equally (brain puzzle,
science, India GK, money/business, mystery, geography, psychology, what-if,
trending) on separate runners. Output is review packages only
(`approved/production_ready/published: false`, 7-day artifacts); it never
uploads. Publishing stays behind the signed-authorisation chain
(independent review -> editorial -> AV QA -> production approval -> release
+ single-upload authorisations); the nine-lane coordinator workflow is a
manual dry-run validator. RAYVAN V2 uploads (2 confirmed 2027-01-01) come
from the separate V2 publisher, whose story pool was starving (remaining 1)
while this lane mass-produces unreviewed packages — supply and demand are
disconnected, and equal fan-out maximises quiz-template monotony.

`astra_v2/nine_lane_planner.py` fixes the planning layer:
- Evidence-weighted lane profiles (what-if/mystery/science up; quiz lanes
  capped; money/trending low for policy/factuality risk) with target
  durations from research buckets.
- `score_candidate`: lane prior minus topic-similarity, hook-pattern
  repetition, mystery-vocabulary, lane saturation, unsourced-factual and
  quiz-decay penalties. Aggregator report now carries `lane_scores`, and
  history rows record `lane`/`hook_pattern` for production anti-repeat.
- `plan_rotation`: deterministic weighted rotation, no lane in previous 2
  slots, quiz lanes never consecutive, daily caps rest lanes; variety.py
  seam attaches style/camera when that module is merged.
- `supply_feed`: ranks only explicitly review-only packages, interleaves
  lanes, stays `publisher_eligible: false` / `review_required: true`.

Owner decision 2027-01-01 implemented: schedule cut to 3 starts/day
(07:00/13:00/16:00 IST) x 3 planned lanes = 9 review packages/day via
`nine_lane_planner matrix`; money/trending retired from rotation (cap 0,
code dormant); aggregator completeness judged against planned lanes.
Supply bridge (`astra_v2/nine_lane_supply_bridge.py`) queues ranked,
gate-passing packages (media QA + originality + copyright attestation +
factual sources + dedupe + quota-estimate budget) as
`awaiting_signed_authorisation` — it never approves or publishes; the
signed chain remains the sole publish path. No quota is consumed by
generation (no uploads); cost is free-runner time and artifact storage.
