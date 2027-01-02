# Beat authoring brief + validation (report-only)

Production Shorts on 2027-01-02 shipped as 4 beats x ~2.1s, far under
the 45-60s experiment band. `astra_v2/short_duration_plan.py` computes
how many additional beats honest length needs; `astra_v2/beat_authoring.py`
is the next wiring step toward generation:

- `authoring_brief(beats)` — per-slot role (hook first,
  cliffhanger/payoff last), target seconds, narration word budget and
  motion/originality requirements; added slots are marked
  `must_be_new_story`.
- `validate_authored_beats(beats)` — fail-closed pre-render check of
  candidate beats: duration in band, narration present and within
  budget, no near-duplicate beats (token overlap), role order, and a
  real-motion cue on every beat (static holds / slow zooms rejected).

Report-only: never renders, uploads, approves, or sets
`publisher_eligible`. Live publisher, quota, copyright and
originality gates are untouched. A generation loop should retry
authoring on named reasons instead of rendering padding.
