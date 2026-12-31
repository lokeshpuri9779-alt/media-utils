# RAYVAN Content Portfolio — Beyond Stories

**Date:** 1 January 2027 · **Trigger:** Lokesh chose Concept C "The Backwards
Banyan", then asked *"Why stories only — more concept and content and best
animation."* This is the answer: the Banyan stays the flagship and identity
anchor, and ten non-story pillars rotate around it so RAYVAN is a channel
with a world, not a single-format story feed.

**Machine-readable twin:** `astra_v2/content_portfolio.py` (`PILLARS`,
`plan_week`, `validate_week`, CLI). **Tests:** `tests/test_content_portfolio.py`.
**Flagship implementation:** `backwards_banyan.py` (built separately) — this
portfolio only reserves its slots; it does not duplicate it.
**Basis:** `YOUTUBE_RESEARCH_2027-01-01.md` + `CONCEPTS_3.md` (goal files).
Nothing here guarantees views or revenue.

## Non-negotiables (inherited safeguards)

- **₹0, procedural, original.** No paid APIs, no reused footage, no copied
  plots/mythology, no gods as characters.
- **Money and trending lanes stay RETIRED** (nine-lane decision, policy).
  No pillar resurrects them under a new name; `validate_week` rejects the
  names `money`/`trending` outright.
- **No AI expert personas.** Nobody on this channel gives health, money or
  legal advice. Psychology = perception/social tricks only, **no medical
  claims, no diagnosis, no "signs you have…"**.
- **Facts need a source check.** Eight of eleven pillars are factual; every
  planned slot for them carries `source_check_required=True`. No checked
  source in the description → the episode is not produced.
- **Plan ≠ publish.** Every slot is `publisher_eligible=False`. Quota,
  copyright and publication approvals are untouched. The portfolio itself is
  opt-in: `ASTRA_PORTFOLIO=1`.
- **General audience, not "made for kids"** (kids RPM is the lowest and MFK
  kills comments/personalisation). Family-safe ≠ child-targeted.
- **Hook law (all pillars):** spoken *statement* at frame 0, mid-action
  visual, on-screen hook line, word-synced captions. No branding opens, no
  "once upon a time", no "watch till the end".

## The portfolio at a glance

| # | Pillar | Family | Share | Cap 7 / 14 | Length | Factual | Job |
|---|---|---|---|---|---|---|---|
| 1 | `banyan_story` — The Backwards Banyan | story | **3/7, 5/14** | 3 / 6 | 25–50s | no | subscribers + identity |
| 2 | `what_if` — What If…? | factual | rotate | 2 / 3 | 35–50s | **source** | watch time, global reach/RPM |
| 3 | `sounds_fake_facts` — Sounds Fake, But True | factual | rotate | 2 / 3 | 28–40s | **source** | reach + shares |
| 4 | `guess_quiz` — Guess Before Kalu | quiz | rotate, capped | 1 / 2 | 25–35s | **source** | comments + replays |
| 5 | `ranking_countdown` — Ranking / Countdown | factual | rotate | 1 / 2 | 35–50s | **source** | completion + comments |
| 6 | `science_visualised` — Science, Visualised | factual | rotate | 2 / 3 | 35–50s | **source** | watch time + saves |
| 7 | `comedy_skits` — Kalu & Co. | comedy | rotate | 2 / 3 | 25–40s | no | reach, sound-off shares |
| 8 | `satisfying_process` — How It Works | factual | rotate | 1 / 2 | 30–45s | **source** | loops + replays |
| 9 | `geography_india_wonders` — India Wonders | factual | rotate | 2 / 3 | 28–45s | **source** | India reach + diaspora |
| 10 | `psychology_tricks` — Psychology Tricks | factual | rotate | 1 / 2 | 30–45s | **source** | comments + saves |
| 11 | `optical_visual_puzzles` — Visual Puzzles | quiz | rotate, capped | 1 / 2 | 20–35s | no* | replays + comments |

\* Optical puzzles are self-evident on screen; any spoken explanation of
*why* the illusion works is still checked like a fact before production.

At 7 uploads/week the flagship takes 3 slots and **4 of the 10 rotating
pillars** appear; history-aware weighting cycles all ten through in roughly
2–3 weeks. At 14/week the flagship takes 5 and 9 rotating pillars appear.
Selection weights favour the proven ceilings (what-if/science/facts >
geography/comedy > ranking/process > psychology > quiz/puzzles), matching
the nine-lane planner's what-if/mystery/science-high, quiz-capped shape.

## Identity coherence: how non-story pillars still feel like RAYVAN

The risk of "more content" is a channel that looks like ten strangers.
RAYVAN coherence is a **layer system** — every pillar keeps the outer layers
and may only break the inner ones:

1. **Wish-leaf device (always, transformed).** The golden leaf is the
   channel's punctuation mark. Each pillar has its own variant, so viewers
   learn "leaf = RAYVAN" while the *form* tells them the format:
   flagship = leaf falls and the world inverts; what-if = leaf splits into
   two timelines; sounds-fake = leaf stamps "TRUE"; quiz = Kalu freezes
   under a falling leaf; ranking = leaves are the rank cards; science =
   leaf cross-section; comedy = Kalu *is* the device (leaf on his head);
   process = leaves tick off the steps; geography = leaf becomes the map
   pin; psychology = Dadi's knowing look over a leaf; optical = the leaf
   itself is the illusion.
2. **Cast cameos, rationed.** Kalu the crow appears outside the flagship
   (quiz host, comedy lead, one silent reaction shot in what-if/science).
   Dadi Kamla appears only where wisdom fits (psychology tag, geography
   proverb button) — never as a fact authority. The Banyan tree itself
   **never** leaves the flagship; its absence is what makes flagship days
   feel like home.
3. **Palette + border (always).** Sunset `#FFAA50`, banyan green `#2E8C46`,
   sindoor `#C8323C`, turmeric `#FFBE3C`, river `#46AAC8`, cream. A pillar's
   style pack may dominate the scene, but the geometric folk border, caption
   styling and end-card stay in identity colours. Minimum two identity
   colours on screen in every frame.
4. **Sound signature (always).** One manjira-bell + leaf-rustle sting at the
   hook and at the payoff, whatever the pillar's music bed. Two seconds of
   audio logo, never a spoken channel name.
5. **Style pack = format signal.** Style rotates *by pillar* (see table in
   code) so a returning viewer reads the format from the thumbnail frame:
   paper-cut = story/process, neon = science/puzzle night, halftone =
   facts/comedy pop, watercolour = geography. Never the same style pack on
   consecutive uploads (planner-enforced preference).

**When to break identity:** festival specials (flagship palette leads,
border goes festival), a genuine news-adjacent science moment (speed beats
polish, border + sting still stay), and A/B tests — one variable at a time,
identity layers 1/3/4 are never the variable. If a pillar only works when
it looks like someone else's channel, it doesn't belong on RAYVAN.

## The pillars

### 1. `banyan_story` — The Backwards Banyan (flagship)

- **Architecture:** wish stated → leaf falls, world inverts → backwards
  chaos escalates → Dadi's proverb reframes it → wish turns out better
  backwards. Formats: Today's Wish (38–50s), Guess the Backwards (25–35s),
  Dadi's Story (38–50s), Festival Wish (35–50s).
- **Hooks:** "This tree grants wishes — backwards. He wished for gold." /
  "She wished her mother-in-law would stop talking. Bad wish." / "The crow
  wished for a bigger beak. Now he can't fly."
- **Style/voice/music:** `paper_cut` / `flat_vector` / `retro_poster`;
  warm narrator ~165 WPM, Dadi voices the proverb; tanpura drone + manjira.
- **Episodes:** (a) a farmer wishes for rain and the river flows uphill
  into his field; (b) a miser wishes his coins would double — they become
  mangoes, and the village feast makes him rich in friends; (c) Festival
  Wish: a child wishes Diwali lights would never go out, so they light the
  river instead.
- **Monetisation role:** subscribers + identity; the "what's today's wish?"
  ritual; Hindi-dub native; best long-form compilation hedge.
- **Risks:** moral-template decay (comedy/mechanic leads, moral implicit);
  religious sensitivity (original tales only, celebratory festivals);
  wish outcomes must never repeat (anti-monotony windows).

### 2. `what_if` — What If…?

- **Architecture:** impossible statement → one change, consequences
  escalate every sentence with a counter/transformation → the surprising
  real anchor fact → "next question?" comment prompt. Kalu reacts, never
  explains.
- **Hooks:** "Dig through Earth. You fall up for 42 minutes." / "The Moon
  left tonight. The tides noticed first." / "Every human jumped at once.
  Earth barely blinked."
- **Length/style:** 35–50s; `flat_vector` / `minimal_silhouette` /
  `neon_night`; bright fast narrator (~180 WPM test band), counter-tick
  SFX, one result chime.
- **Episodes:** (a) what if the monsoon arrived in one day; (b) what if
  you fell through the Earth (42-minute anchor); (c) what if the Banyan's
  roots held up the village (fiction-tagged bridge episode).
- **Monetisation role:** watch time + the most global audience → best RPM
  geography mix on the channel; saves.
- **Risks/fact-check:** the anchor numbers must be sourced; hypotheticals
  labelled as hypotheticals on screen; no disaster fear-bait, no
  health/money/legal what-ifs.

### 3. `sounds_fake_facts` — Sounds Fake, But True

- **Architecture:** sounds-fake statement → visual proof built on screen →
  leaf stamps TRUE → one-line "how we know" + source in description.
  Variant: three facts, one is fake, reveal at the end (comments).
- **Hooks:** "This village in India has no doors — and no theft." /
  "Honey never expires. Archaeologists tasted the proof." / "A day on
  Venus is longer than its year."
- **Length/style:** 28–40s; `comic_halftone` / `flat_vector` /
  `retro_poster`; punchy narrator, stamp SFX.
- **Episodes:** (a) Shani Shingnapur's doorless houses (checked, respectful
  framing); (b) the 3,000-year-old honey; (c) three-facts-one-fake:
  octopus hearts / banana berries / goldfish memory (the fake).
- **Monetisation role:** reach + shares; the classic new-viewer door.
- **Risks/fact-check:** highest fact-check burden per second — two
  independent sources or it doesn't run; no "scientists baffled", no
  medical/miracle claims, correct the record in a pinned comment if wrong.

### 4. `guess_quiz` — Guess Before Kalu

- **Architecture:** question with stakes → 3 options on leaf cards →
  freeze, countdown, Kalu sweats → reveal + one-line why → "did you beat
  Kalu?" Genuine choice prompts only, never "comment X to unlock".
- **Hooks:** "Three keys. One opens the well. Kalu picks first." /
  "Bigger: a blue whale's heart or a small car?" / "One of these three
  facts is lying."
- **Length/style:** 25–35s; `flat_vector` / `comic_halftone` /
  `neon_night`; game-show-lite procedural bed, tick + reveal sting.
- **Episodes:** (a) bigger-or-smaller scale ladder (ant → bus → whale);
  (b) which river is longest, map morph reveal; (c) spot-the-lie animal
  edition.
- **Monetisation role:** comments + replays. **Capped at 1/week (2 at
  14)** — quiz volume decays into template risk (research: quiz channels
  with huge catalogues, tiny recent medians).
- **Risks/fact-check:** answers sourced; options must be genuinely
  contestable (no joke option); never consecutive with optical puzzles
  (quiz family rule, planner-enforced).

### 5. `ranking_countdown` — Ranking / Countdown

- **Architecture:** "number one will annoy you" tease → #5→#2 fast, each
  with a visual proof → pause before #1 → #1 + "your ranking?" prompt.
  Ranking criterion stated on screen (size, age, speed — measurable, not
  vibes).
- **Hooks:** "The biggest tree in India is not the one you think." /
  "Five bridges. The longest is not first." / "Ranked by age: the winner
  is alive."
- **Length/style:** 35–50s; `retro_poster` / `flat_vector` /
  `comic_halftone`; leaf rank-cards flip in; rising percussion.
- **Episodes:** (a) 5 largest banyan canopies (flagship-adjacent);
  (b) 5 Indian places ranked by how impossible they look; (c) fastest
  animals ranked by *relative* speed (body-lengths/sec — the twist).
- **Monetisation role:** countdown completion = watch time; disagreement
  = comments. Ranking median 87,200 in research sample.
- **Risks/fact-check:** every entry sourced with the criterion; no
  people-ranking, no "richest/poorest" (money lane in disguise), no
  country-vs-country bait.

### 6. `science_visualised` — Science, Visualised

- **Architecture:** invisible thing named → cross-section/zoom ladder
  makes it visible → scale comparison a child can hold → payoff sentence
  restates the wonder. A visual change every sentence; never a lecture.
- **Hooks:** "Inside a raindrop, a whole storm is hiding." / "Your shadow
  is faster than you. Here's the race." / "Zoom in 1,000 times. The leaf
  becomes a city."
- **Length/style:** 35–50s; `minimal_silhouette` / `neon_night` /
  `flat_vector`; calm-curious narrator, soft synth + manjira sting.
- **Episodes:** (a) why the sky is blue, shown as bouncing light;
  (b) how a banyan's aerial roots become trunks (identity bridge);
  (c) the water cycle inside one leaf.
- **Monetisation role:** watch time + saves; global, dub-friendly, best
  RPM geography with what-if.
- **Risks/fact-check:** simplifications must stay true (flag analogies as
  analogies); no health/body-advice science; sources in description.

### 7. `comedy_skits` — Kalu & Co.

- **Architecture:** one tiny lie/scheme → slapstick escalation (nobody
  hurt, ever) → the lie boomerangs → visual punchline, loopable last
  frame. Reads with sound off.
- **Hooks:** "Kalu sold the same mango nine times. To Dadi." / "He wished
  for a louder caw. The whole village heard his secrets." / "One umbrella.
  Four crows. Monsoon."
- **Length/style:** 25–40s; `flat_vector` / `comic_halftone` /
  `storybook_3d`; dholak-style procedural percussion, character whistle
  motifs, minimal dialogue.
- **Episodes:** (a) Kalu's mango stall vs the honest tortoise customer;
  (b) Kalu tries to carry the river home in a bucket; (c) the peacock
  fashion show Kalu crashes with a leaf hat.
- **Monetisation role:** reach + shares; comedy median 62,800 / animals
  58,100 in research. Cast loyalty feeds flagship subscriptions.
- **Risks:** general-audience family comedy, not made-for-kids; no
  animal-distress templates; joke first, lesson never stated.

### 8. `satisfying_process` — Satisfying Process / How It Works

- **Architecture:** raw material shown → hidden steps revealed in order,
  each step a satisfying transformation → finished object → perfect loop
  back to the raw material.
- **Hooks:** "Watch mud become a diya." / "Seven hidden steps inside a
  paper kite." / "This leaf becomes a plate. No glue."
- **Length/style:** 30–45s; `paper_cut` / `minimal_silhouette` /
  `watercolour`; near-ASMR procedural foley, sparse narration.
- **Episodes:** (a) clay → diya → lit at dusk; (b) how a handloom pattern
  appears thread by thread; (c) inside a stepwell: how it cools the air.
- **Monetisation role:** loops/replays + watch time; highly saveable.
- **Risks/fact-check:** process steps must be accurate (source-checked);
  respect craft traditions — show, don't exoticise; no dangerous DIY.

### 9. `geography_india_wonders` — Geography / India Wonders

- **Architecture:** named-place shock → map morphs to the place → the
  wonder visualised at scale → one human detail → leaf map-pin end card.
- **Hooks:** "This Indian village has no doors — and no theft." / "A lake
  in India that turns pink." / "The bridge here is alive, and growing."
- **Length/style:** 28–45s; `watercolour` / `retro_poster` /
  `flat_vector`; warm narrator, bansuri-ish plucks.
- **Episodes:** (a) Meghalaya's living root bridges; (b) Lonar crater
  lake; (c) the floating islands of Loktak Lake.
- **Monetisation role:** India reach + diaspora WhatsApp-forward shares;
  seasonal/festival search hooks.
- **Risks/fact-check:** place facts sourced and current; no poverty/
  "weird India" framing; religious sites celebratory and accurate or not
  covered.

### 10. `psychology_tricks` — Psychology Tricks (no medical claims)

- **Architecture:** "your brain just did it" demo on the viewer → the
  named effect → replay showing the trick → Dadi's knowing-look tag:
  "the mind sees what it expects."
- **Hooks:** "Count the passes. You will miss the crow." / "These two
  lines are the same length. Your eyes disagree." / "Read the colour,
  not the word. Go."
- **Length/style:** 30–45s; `minimal_silhouette` / `paper_cut` /
  `neon_night`; playful narrator, pause beats for the viewer to try.
- **Episodes:** (a) selective attention (count passes, miss Kalu);
  (b) Stroop effect with festival colours; (c) the anchoring trick in a
  market stall (shown, not taught as a sales tactic).
- **Monetisation role:** comments ("I missed it!") + saves; psychology
  facts showed small-channel breakouts in research.
- **Risks/fact-check — hard lines:** perception/social effects only;
  **no** diagnosis, disorders, therapy, "signs of…", personality-test
  claims, or manipulation how-tos. Named effects cited to their source.
  Dadi is a storyteller, never a therapist persona.

### 11. `optical_visual_puzzles` — Optical / Visual Puzzles

- **Architecture:** stare-and-see setup → timed attempt with on-screen
  counter → reveal (outline/highlight) → "how many did you get?" The
  wish-leaf is the illusion object.
- **Hooks:** "Stare at the leaf. Now look at the sky." / "There are seven
  crows hiding. Find them." / "Which circle is bigger? Trick question."
- **Length/style:** 20–35s; `minimal_silhouette` / `neon_night` /
  `comic_halftone`; minimal narration, tick + reveal sting.
- **Episodes:** (a) afterimage leaf; (b) count-the-hidden-Kalus;
  (c) Müller-Lyer arrows as village rooftops.
- **Monetisation role:** replays + comments; cheapest pillar to produce.
- **Risks:** capped like quiz and never consecutive with it; illusion must
  actually work on a phone screen (test at 1080×1920, arm's length);
  no flashing/strobe effects (photosensitivity).

## Weekly schedule

**7/week (default, flagship-heavy).** Flagship on 3 days, never adjacent;
4 rotating pillars fill the rest. Example — actual planner output,
`plan_week(seed=20270101, uploads=7)`:

| Slot | Pillar | Format | Hook type | Style | Length | Source check |
|---|---|---|---|---|---|---|
| 0 | banyan_story | guess_the_backwards | regret_statement | paper_cut | 25s | — |
| 1 | geography_india_wonders | place_that_shouldnt_exist | named_place_shock | retro_poster | 36s | ✔ |
| 2 | banyan_story | dadis_story | proverb_tease | paper_cut | 40s | — |
| 3 | ranking_countdown | ranked_by_size_or_age | number_one_tease | comic_halftone | 50s | ✔ |
| 4 | psychology_tricks | named_effect_demo | named_effect | minimal_silhouette | 33s | ✔ |
| 5 | banyan_story | dadis_story | wish_statement | flat_vector | 48s | — |
| 6 | sounds_fake_facts | three_facts_one_fake | number_shock | comic_halftone | 35s | ✔ |

Suggested posting windows (minor lever vs hook/retention): 4–6pm or
7–9pm IST weekdays, Friday 4–7pm priority. Feed the previous week's slots
back as `history` so rotation, style and hook anti-repeat keep working.

**14/week (optional variant, 2/day).** Flagship 5, nine rotating pillars,
quiz-family still never consecutive and capped at 2 each. Only adopt if
quality holds — research says above 2–3/day, sameness risk beats growth;
14/week is the ceiling this portfolio endorses, and every slot must still
be genuinely distinct.

## Anti-monotony rules (planner-enforced where marked)

1. Never the same pillar on consecutive uploads. *(enforced)*
2. Quiz-family (`guess_quiz`, `optical_visual_puzzles`) never consecutive,
   each capped 1/week at 7, 2/week at 14. *(enforced)*
3. Flagship exactly 3/7 (5/14), positions vary by seed — no metronome.
   *(enforced)*
4. Non-flagship pillars are distinct within a week; recent-history pillars
   are down-weighted and missing pillars boosted, so all ten rotate.
   *(enforced)*
5. Style pack and hook type avoid the previous slot and the last history
   entries when alternatives exist. *(enforced preference)*
6. Same pillar + same format + same hook type within 14 days is a repeat,
   whatever the topic — change one axis. *(editorial)*
7. Wish outcomes, fact subjects and ranking criteria keep their own
   anti-repeat windows in their supply lists. *(editorial)*
8. Titles: hook restated, subject first, 21–40 chars; identical templated
   comment prompts are banned. *(editorial)*

## What NOT to do

- **No money lane, no trending lane** — not renamed, not "just once".
- **No AI expert personas** (doctor/lawyer/financial guru, cartoon or
  otherwise); no health/money/legal advice in any pillar.
- **No medical psychology**: no disorders, diagnosis, therapy or
  "signs you…" content.
- **No unchecked facts**, no "scientists baffled", no fake-urgency news
  voice. Wrong fact → pinned correction, not silent deletion.
- **No template farming**: same situation/same outcome with swapped nouns
  is exactly the inauthentic-content pattern enforcement targets.
- **No made-for-kids drift**, no animal distress, no strobe effects, no
  religious mockery, no copied mythology/Panchatantra plots.
- **No volume beyond distinctness**: if a slot can't be made genuinely
  different, skip the slot — cadence never outranks originality.
- **No publishing from the planner**: `publisher_eligible` stays `False`;
  quota/copyright/approval gates decide what ships.

## Using the planner

```bash
ASTRA_PORTFOLIO=1 python3 -m astra_v2.content_portfolio plan --seed 20270101 --uploads 7
ASTRA_PORTFOLIO=1 python3 -m astra_v2.content_portfolio plan --seed 42 --uploads 14 \
    --history banyan_story,what_if,banyan_story,comedy_skits
python3 -m astra_v2.content_portfolio pillars          # JSON definitions
python3 -m astra_v2.content_portfolio validate plan.json   # fail-closed check
```

`plan_week(seed, history, uploads)` is deterministic (same inputs → same
week), pure stdlib, and every plan it returns passes `validate_week`.
`validate_week` rejects: retired/unknown pillars, wrong flagship share, cap
violations, adjacent same pillar, consecutive quiz-family, disallowed
style/hook, out-of-range length, factual slots missing the source-check
flag, wrong identity device, and any `publisher_eligible=True`.
