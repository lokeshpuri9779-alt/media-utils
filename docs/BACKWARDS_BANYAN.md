# The Backwards Banyan — RAYVAN identity lane

Lokesh's chosen concept (Concept C, 2027-01-01). Promise: **"Every wish
comes true — backwards."** Original folk-tale world: Kesarwadi village,
Dadi Kamla interprets each backwards wish with a proverb, Kalu the crow
wishes first and regrets loudest, the Banyan speaks rarely in riddles.

## Enable (opt-in only)

`ASTRA_BANYAN=1`. Off by default; planning/data only — never renders,
uploads or publishes. Every verdict `publisher_eligible: false`, episodes
`production_ready: false`; existing quota/copyright/approval gates decide.

## Formats (weekly rotation 3/2/1/1, anti-repeat wish/setting/hook)

| Format | Length | Share | Job |
|---|---|---|---|
| Today's Wish | 38–50s | 3/week | Subscribers, identity |
| Guess the Backwards | 25–35s | 2/week | Comments, replays |
| Dadi's Story | 38–50s | 1/week | Watch time, family shares |
| Festival Wish | 35–50s | 1/week | Seasonal reach (celebratory only) |

## Identity

Palette sunset orange / banyan green / sindoor red / turmeric / river
blue / cream. Motifs: golden wish-leaf inversion (every episode, never an
intro), diya row, river bend, geometric border, peacock witness. Sound:
tanpura drone + manjira bells, wish-leaf chime / inversion whoosh / crow
caw signature, SFX cap 5/episode, −14 LUFS master. Narrator ~165 WPM,
English original (auto-dub incl. Hindi).

## Cast renderability (honest limitation)

Renderable now (directed icons / flat shapes): Kalu crow, the Banyan,
peacock, village/river/diya shapes. **Not yet**: Dadi Kamla and rotating
villagers are human figures — designed as flat folk silhouettes with one
signature item each (turmeric dupatta; oversized trade prop) so they stay
consistent without reference artwork, but silhouette rigs (seated/standing,
4 expressions, prop anchors) + an approved reference sheet are still
needed before human-led episodes render. Crow/peacock/tree-led episodes
(Guess the Backwards, Kalu wishes) can carry early output.

## Originality / sensitivity

Original tales only: no deities as characters, no copied mythology, no
retold Panchatantra/Jataka plots, no ritual mockery. Validator fail-closes
on banned terms, hook-as-question, architecture/duration/SFX violations
and self-approval flags.

## Pilot + season

Pilot `banyan-s01e01` "He Wished for Gold Coins" — 45s, 6 beats, frame-0
statement hook, timed captions, SFX cues, comment prompt, echo ending
teasing Kalu's beak wish. Season 1: 12 authored wishes in
`astra_v2/backwards_banyan.py` (`SEASON_1`), finale grants one wish
forwards. CLI: `python3 -m astra_v2.backwards_banyan pilot|week <seed>|season`.

## Next render steps

1. Human silhouette rigs + approved Dadi/villager reference sheet.
2. Wish-inversion transform (palette swap + gravity tilt) in renderer.
3. Scene-intent → directed-icon wiring for pilot beats; visual QA vs
   concept frame; variety/originality gates on rendered output.
4. Voice casting test for Dadi/Kalu/Banyan against local Kokoro voices
   (only `af_heart` verified in-repo today).
5. Enable `ASTRA_BANYAN=1` for one arc after PR merge; measure
   viewed-vs-swiped + avg % viewed before scaling cadence.
