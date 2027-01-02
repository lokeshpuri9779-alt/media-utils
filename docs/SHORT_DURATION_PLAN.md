# Short duration planner (report-only)

Production Shorts on 2027-01-02 repeatedly shipped as 4 story beats of
~2.1s (~8.4s of beats), far under the agreed 45–60s experiment band.
`astra_v2/short_duration_plan.py` plans the honest route into the band:

- **No padding.** Existing beats may stretch at most 1.5× and never past
  6.0s each. Four 2.1s beats honestly reach only 12.6s — claiming 45s
  from them would mean slower zooms on near-static frames.
- **Added beats carry story.** The planner counts how many additional
  beats at an ideal 4.5s are needed and assigns narrative roles: hook,
  setup, complication, escalation…, turn, cliffhanger/payoff.
- **Narration budget.** 45–60s at a calm 2.5 words/s is ~112–150 spoken
  words, so added beats need new spoken story, not silence.
- **Added-beat requirements:** new story information (not repeats),
  real motion (not near-static), narration inside the word budget,
  caption background 70% transparent.

The planner is pure and report-only: it never mutates beats, renders,
uploads or approves, and `publisher_eligible` is always `False`.
Invalid input fails closed with named reasons. Wiring the plan into
generation (beat authoring for the added slots) is the next separate,
tested step; quota, copyright, originality and publication gates are
untouched.
