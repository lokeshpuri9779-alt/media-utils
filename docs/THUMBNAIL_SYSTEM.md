# Thumbnail / title / hook packaging (views levers)

`astra_v2/thumbnail_system.py` — opt-in, additive, `publisher_eligible`
always False. Packaging never approves publication.

- **Thumbnails**: Shorts cover 1080×1920, long-form 1280×720. Big text
  ≤4 words / ≤28 chars, stroked for contrast, character close-up rigs
  (Kalu crow: turmeric tail feather, beak/eye emotion; Dadi Kamla:
  turmeric dupatta, glasses, bindi, bangles), golden wish-leaf motif,
  5 palettes, 5 emotions. `thumbnail_variants()` gives A/B/C
  (shock/sunset, joy/river, curious/sindoor) per video for CTR testing.
- **Title scorer**: 21–40 chars, Part N last, statement > question,
  clickbait phrases penalised. Pass ≥70.
- **Hook variants**: 3 scored statement hooks per content pillar
  (all 11 portfolio pillars), curiosity-gap markers, intro greetings fail.
- **Packaging QA**: title/thumbnail/hook coherence — promise words must
  overlap hook/payoff words or it fails as clickbait mismatch; thumbnail
  repeating the whole title fails (no curiosity gap); contrast flagged.

Enable one lever at a time and measure CTR / viewed-vs-swiped before
scaling. No views guaranteed.

## Palette v2
Complementary pairs on desaturated dark grounds (60-30-10): blue/marigold,
teal/coral, forest/coral, violet/yellow, teal/sindoor. Warm halo disc behind
character for value separation; identity colours fixed. Text contrast >=8:1
(v1 sunset was 2.35:1), crow-on-halo >=11:1. Colour scripts per scene/emotion
in `COLOUR_SCRIPTS` / `EMOTION_PALETTE`; audit via `palette_report()`.
