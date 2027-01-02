# Short duration ordering (45-60s experiment)

Production Shorts on 2027-01-02 ran ~34-38s because the supply at the
front of the catalogue carries ~100-111 narration words; beat
`duration` metadata (2.1s) is a renderer minimum, not spoken length,
and the final runtime is the narration audio. Duration-ready supply
(~154-168 words) already exists behind it.

`astra_v2/duration_ordering.py` predicts runtime from narration words
at the renderer's pace (155 wpm at speed 1.0, voice speed 1.09, plus
0.24s per scene) and stable-reorders candidates in
`astra_v2/creative.py` so predicted 45-60s stories are considered
first. Shorter stories remain as fallback, over-60s predictions go
last, serialised preload keeps episode order, and nothing is
excluded, approved or made publisher-eligible. No narration is
padded, slowed or repeated; all quota, copyright, originality and
publication gates downstream are unchanged. Each run logs
`ASTRA_DURATION_ORDER=` band counts so the effect is measurable from
receipts and rendered durations, not assumed.
