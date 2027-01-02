# Shadow scorecard

`astra_v2/shadow_scorecard.py` computes the production (A) vs shadow
(B) comparison behind Lokesh's promotion rule: >=5 paired same-brief
samples, B matching/beating A on motion, 45-60s length, 70%-transparent
captions and a first-2s hook, verified Rs0 cost, and a Lokesh-approved
sample. Report-only; `publisher_eligible` is always False and the live
publisher/gates are untouched. Unmeasured fields fail closed.
