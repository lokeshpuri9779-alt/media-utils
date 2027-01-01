# Volume test: ramp toward 66 published/day

Lokesh decision (2027-01-01): high-volume test, policy risk accepted,
target at least 66/day. Code: `astra_v2/volume_test.py`, off unless
`ASTRA_VOLUME_TEST=1`. Safeguards are never bypassed: quota, copyright,
originality, monotony and approval gates only reduce/stop the ramp.
`publisher_eligible` is always False; signed authorisation unchanged.

## Feasibility verdict: NOT feasible today; conditionally feasible later

| Constraint | Evidence | 66/day? |
|---|---|---|
| Publisher code cap | `ASTRA_MAX_DAILY_UPLOADS` default 100, spacing floor 5 min (`astra_v2/run.py`, `control.due`) | Yes, 5.5h spacing minimum |
| YouTube quota, uploads bucket | `quota_ledger` DEFAULT_LIMITS uploads=100/day (Jun 2026 model) | Yes, 66/100, 34 headroom |
| YouTube quota, legacy shared pool | 1600 units/upload vs 10,000/day (`nine_lane_supply_bridge`) | **No: 6/day max** — verify model in Cloud console first |
| Supply | Pool hit 1 (2027-01-01), +24 authored in PR #1697; nine-lane 9 review packages/day; buffer minimum 30 | **No**: inflow ~9–33/day, pool lasts <1 day at 66 |
| Render capacity | Caption batch 3 parallel, 35-min timeout; Banyan render 55-min timeout, 3/week | ~12 min/video ⇒ 792 runner-min/day ≈ 4.4 wall-hours at 3 parallel — feasible on free runners if lanes scale, not current schedule |
| Distinctness | 8 style packs, 8 formats, `variety.score_batch` fails >50% dominance/consecutive repeats | Each style repeats ~8×/day; monotony + inauthentic-content risk scales with volume |
| Measurement | Analytics blind since Oct 2026 (403 scope) | Cannot advance stages without viewed-vs-swiped |

## Ramp (staged, stop conditions in code)

2 → 4 → 8 → 16 → 32 → 48 → 66 published/day, minimum 3–5 days/stage.
Advance only when all green: viewed-vs-swiped ≥0.55, avg view % ≥45,
originality fail rate ≤10%, zero monotony-fail days, zero duplicates,
zero quota rejections, zero policy signals, supply buffer ≥30.
Rollback on quota rejection / duplicate / originality breach / low
viewed-vs-swiped. **Stop immediately on any policy signal**
(claim, strike, limited ads, inauthentic-content notice).
Missing analytics = hold, never advance blind.

## What must happen before stage >6/day

1. Verify quota model in Google Cloud console (uploads bucket vs legacy).
2. Fix analytics scope (`yt-analytics.readonly`) — ramp is unmeasurable without it.
3. Supply inflow ≥66 distinct, gate-passing items/day sustained
   (authoring + nine-lane scale-up), buffer ≥30 at all times.
4. Monotony/originality gates passing at each stage's batch size.

## Honest expectation

66/day is a volume experiment, not a monetisation strategy: research
shows template volume decays and mass-produced sameness is the exact
inauthentic-content trigger. The ramp exists to find the ceiling
empirically with automatic rollback, not to jump straight to 66.
