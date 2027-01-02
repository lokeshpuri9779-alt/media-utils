# Long-form ramp to 12/day

Lokesh decision (2027-01-02): increase long-form to 12/day, staged, with
quota/supply/gates intact and no manual work. `astra_v2/long_ramp.py` is
the report-only planner for that ramp; it never uploads or approves
(`publisher_eligible` is always False) and is advisory unless
`ASTRA_LONG_RAMP=1`.

## Stages

2 → 4 → 6 → 8 → 10 → 12 long/day, minimum 3/3/3/4/4 days per stage.
Advance only with confirmed receipts ≥90% of planned, zero policy
signals, zero quota rejections, originality fail rate ≤10% and supply
buffer at least the next stage's cap. Quota rejection or originality
failure rolls back one stage; any policy signal stops the ramp.

At 12/day, slots spread 07:00–22:30 IST (about every 84 minutes) — that
cadence is itself a notification-fatigue / inauthentic-content risk, which
is why each stage must be earned, not scheduled.

## What blocks 12/day today (verified in repo, 2027-01-02)

1. **Supply**: `longform.choose_episode` caps sourced long supply at
   2/day (strict AM/PM slots; one Planet Clocks episode + fresh sourced
   trend briefs). 12/day needs 12 distinct, sourced, gate-complete
   8–12 minute episodes daily.
2. **Quota**: legacy shared-pool model = 6 uploads/day total including
   Shorts. The 100/day uploads-bucket model is unverified for this
   project; the planner fails closed at 6 total until verified.
3. **Cadence wiring**: `long_upload_due` 12h spacing and manifest
   `long_cap=1` defaults must move stage by stage behind the existing
   publisher gates (quota ledger, kill switch, copyright/originality,
   signed manifest, verified receipts). Live defaults are unchanged by
   this planner.

## Next wiring steps (separate, tested)

- Verify the quota model in the Cloud console (owner-visible fact).
- Grow sourced long supply beyond 2/day (more trend topics / authored
  episodes) and measure gate-complete supply per day.
- Pass `plan_long_day(...)["manifest_long_cap"]` and
  `spacing_minutes(cap)/60` into the manifest builder and
  `long_upload_due` per stage, only after stage evidence is green.
