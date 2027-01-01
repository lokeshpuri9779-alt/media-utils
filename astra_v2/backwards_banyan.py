"""The Backwards Banyan — RAYVAN channel identity lane (opt-in, additive).

Lokesh chose Concept C (``CONCEPTS_3.md``, 2027-01-01): an original
folk-tale world where the village banyan grants one wish a day, always
backwards.  Promise: "Every wish comes true — backwards."

Boundaries (unchanged from the rest of Astra)
---------------------------------------------
* Opt-in only: ``ASTRA_BANYAN=1`` (or ``enabled=True``).  Defaults, master
  pipeline, quota/copyright/approval safeguards untouched.
* Planning/data only: never renders, uploads or publishes.  Every verdict
  carries ``publisher_eligible: False`` and episodes carry
  ``production_ready: False`` — existing gates decide publishability.
* Original tales only: no deities as characters, no copied mythology, no
  retold Panchatantra plots, no ritual mockery.  The validator fail-closes
  on a banned-terms list so a careless script cannot slip through.
* Rs 0: seeded local data/planning only, no paid APIs, no keys, no network.
* Human-rig limitation is explicit: Dadi/villagers are designed as flat
  folk silhouettes with one signature item each (readable at thumbnail
  size, consistent without reference artwork).  ``renderable_now`` flags
  what today's directed-icon renderer can draw (crow, peacock, tree,
  village shapes); human silhouette rigs + approved artwork are flagged
  as needed, never silently assumed.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re

LANE_ENV = "ASTRA_BANYAN"
PROMISE = "Every wish comes true — backwards."
WORDS_PER_SECOND = 2.75  # ~165 wpm warm storytelling pace (concept doc)

# ---------------------------------------------------------------------------
# Channel identity
# ---------------------------------------------------------------------------

PALETTE = {
    "sunset_orange": "#FFAA50",
    "banyan_green": "#2E8C46",
    "sindoor_red": "#C8323C",
    "turmeric": "#FFBE3C",
    "river_blue": "#46AAC8",
    "cream": "#FFF3DC",
    "ink": "#2A1A12",
}

MOTIFS = {
    "golden_wish_leaf": (
        "A golden leaf falls, flips, and the world visibly inverts "
        "(palette swap + gravity tilt) the instant the wish lands. "
        "Present in every episode; never an intro/logo sequence."
    ),
    "diya_row": "Lit diyas mark dusk scenes and the proverb beat.",
    "river_bend": "The river bends past the banyan; backwards wishes make it flow uphill.",
    "geometric_border": "Original folk-inspired geometric border, pattern rotates per format.",
    "peacock_witness": "A peacock reacts silently at the twist; no dialogue, pure visual punctuation.",
}

# Cast designed for silhouette/icon rendering: one signature item each,
# readable in half a second, consistent without reference artwork.
CAST = {
    "dadi_kamla": {
        "role": "Interpreter of backwards wishes; her proverb lands as the twist.",
        "signature_item": "turmeric-yellow dupatta over sindoor-red sari silhouette",
        "silhouette": "seated elder, white bun, walking stick, brass lota",
        "expressions": ("knowing_smile", "raised_brow", "gentle_scold", "laughing"),
        "renderable_now": False,
        "artwork_needed": "human silhouette rig (seated/standing, 4 expressions) + approved reference sheet",
    },
    "kalu_crow": {
        "role": "Wishes first, regrets loudest; comic engine and audience surrogate.",
        "signature_item": "one turmeric-yellow tail feather",
        "silhouette": "glossy ink-black crow, oversized beak for expression",
        "expressions": ("proud", "shocked", "sheepish", "delighted"),
        "renderable_now": True,
        "artwork_needed": None,
    },
    "the_banyan": {
        "role": "Grants one wish a day, backwards; speaks rarely, in riddles.",
        "signature_item": "golden wish-leaf canopy, hanging aerial roots as curtain",
        "silhouette": "vast flat canopy, trunk hollow shaped like a doorway",
        "expressions": ("still", "leaf_shiver", "root_curtain_part"),
        "renderable_now": True,
        "artwork_needed": None,
    },
    "peacock": {
        "role": "Silent witness; tail fan opens only at the proverb twist.",
        "signature_item": "river-blue neck, turmeric eye-spots",
        "silhouette": "folk-poster peacock, fan as semicircle backdrop",
        "expressions": ("watching", "fan_open", "head_tilt"),
        "renderable_now": True,
        "artwork_needed": None,
    },
    "rotating_villager": {
        "role": "Brings today's wish; new face, trade and flaw each episode.",
        "signature_item": "one trade prop (sickle, ledger, clay pot, umbrella...)",
        "silhouette": "flat folk figure, trade prop oversized for readability",
        "expressions": ("hopeful", "stunned", "sheepish", "grateful"),
        "renderable_now": False,
        "artwork_needed": "human silhouette rig (standing/walking, prop anchors) + approved reference sheet",
    },
}

WORLD = {
    "village": "Kesarwadi (original fictional village)",
    "places": ("banyan square", "river bend", "potter's lane", "mango orchard",
               "village well", "weekly haat ground", "school veranda",
               "ferry ghat", "paddy bund", "old stepwell"),
    "rule": "One wish a day, spoken under the banyan, granted backwards before sunset.",
    "tone": "Warm magical comedy; moral implicit, never lectured.",
}

VOICES = {
    # Only af_heart is verified in-repo; other roles are casting specs to
    # test against local Kokoro voices, never invented voice ids.
    "narrator": {"voice": "af_heart", "speed": 1.0, "wpm_target": 165,
                 "spec": "warm storytelling narrator"},
    "dadi_kamla": {"voice": "af_heart", "speed": 0.92, "wpm_target": 150,
                   "spec": "elderly warmth, proverb delivered slow; casting test needed"},
    "kalu_crow": {"voice": "af_heart", "speed": 1.12, "wpm_target": 185,
                  "spec": "bright comic, short bursts; pitch-shift in mix if available"},
    "the_banyan": {"voice": "af_heart", "speed": 0.85, "wpm_target": 135,
                   "spec": "one deep riddle line per episode maximum"},
}

SOUND_IDENTITY = {
    "bed": "tanpura-like drone + soft manjira bells (procedural, per-story seeded)",
    "ambience": "leaf-rustle, diya-crackle, distant river",
    "signature_sfx": ("wish-leaf chime", "inversion whoosh", "crow caw",
                      "manjira accent on proverb", "diya flame puff"),
    "sfx_cap_per_episode": 5,
    "master": "-14 LUFS / -1.5 dBTP (audio_master two-pass)",
}

IDENTITY = {
    "name": "The Backwards Banyan",
    "channel": "RAYVAN",
    "promise": PROMISE,
    "palette": PALETTE,
    "motifs": MOTIFS,
    "cast": CAST,
    "world": WORLD,
    "voices": VOICES,
    "sound": SOUND_IDENTITY,
    "visual_language": (
        "Warm folk-poster flat shapes, geometric borders, diyas/river/"
        "village houses/peacock; wish-inversion palette swap on landing."
    ),
    "language": "English original (auto-dub incl. Hindi); Hindi cohort test later.",
    "publisher_eligible": False,
}

# Originality / sensitivity guard: fail-closed banned terms for scripts.
BANNED_TERMS = (
    "krishna", "rama", "shiva", "vishnu", "ganesh", "hanuman", "durga",
    "lakshmi", "saraswati", "brahma", "indra", "panchatantra",
    "jataka", "ramayana", "mahabharata", "bhagavad",
)

# ---------------------------------------------------------------------------
# Formats + rotation planner
# ---------------------------------------------------------------------------

FORMATS = {
    "todays_wish": {
        "title": "Today's Wish", "min_seconds": 38, "max_seconds": 50,
        "per_week": 3, "job": "subscribers, identity",
        "architecture": ("hook", "wish", "backwards_lands", "chaos",
                         "dadi_proverb", "echo"),
        "ember": "sunset_orange",
    },
    "guess_the_backwards": {
        "title": "Guess the Backwards", "min_seconds": 25, "max_seconds": 35,
        "per_week": 2, "job": "comments, replays",
        "architecture": ("hook", "wish", "freeze_guess", "reveal", "echo"),
        "ember": "turmeric",
    },
    "dadis_story": {
        "title": "Dadi's Story", "min_seconds": 38, "max_seconds": 50,
        "per_week": 1, "job": "watch time, family shares",
        "architecture": ("hook", "tale_setup", "tale_twist", "modern_echo",
                         "dadi_proverb", "echo"),
        "ember": "sindoor_red",
    },
    "festival_wish": {
        "title": "Festival Wish", "min_seconds": 35, "max_seconds": 50,
        "per_week": 1, "job": "seasonal reach",
        "architecture": ("hook", "festival_wish", "backwards_lands",
                         "celebration_twist", "dadi_proverb", "echo"),
        "ember": "river_blue",
    },
}

# Wish/settings pools for anti-repeat planning (season arc below is authored).
WISH_POOL = (
    "coins that never run out", "a voice everyone obeys", "rain only on my field",
    "the biggest mangoes in the district", "never to feel hungry",
    "a house taller than the banyan", "to hear what animals say",
    "hands that never tire", "a shadow that does the work",
    "the river to bring gifts", "everyone to agree with me",
    "to run faster than the wind", "a pot that cooks by itself",
    "to forget every sorrow", "the moon closer for my courtyard",
    "a beak of gold", "neighbours who never borrow",
    "a road that shortens itself", "to sleep through every worry",
    "the well to fill with sweet water",
)
HOOK_PATTERNS = ("statement", "consequence_first", "crow_regret",
                 "dadi_warning", "impossible_sight", "number")


def lane_enabled(enabled: bool | None = None) -> bool:
    if enabled is not None:
        return bool(enabled)
    return os.environ.get(LANE_ENV) == "1"


def plan_week(seed: str, history: list[dict] | None = None,
              enabled: bool | None = None) -> dict:
    """Deterministic 7-slot weekly rotation (3/2/1/1), anti-repeat enforced.

    ``history`` rows may carry wish/setting/hook_pattern/format of recent
    uploads; wishes/settings/hooks from history are banned this week and
    no format repeats on adjacent days.  Flagship (Today's Wish) gap <=2.
    """
    if not lane_enabled(enabled):
        return {"enabled": False, "slots": [], "publisher_eligible": False}
    history = history or []
    banned_wishes = {h.get("wish") for h in history}
    banned_settings = {h.get("setting") for h in history}
    banned_hooks = {h.get("hook_pattern") for h in history}
    rng = random.Random(hashlib.sha256(seed.encode()).hexdigest())

    wishes = [w for w in WISH_POOL if w not in banned_wishes]
    settings = [s for s in WORLD["places"] if s not in banned_settings]
    hooks = [h for h in HOOK_PATTERNS if h not in banned_hooks] or list(HOOK_PATTERNS)
    if len(wishes) < 7 or len(settings) < 4:
        return {"enabled": True, "slots": [], "error": "pool_exhausted",
                "publisher_eligible": False}
    rng.shuffle(wishes); rng.shuffle(settings)

    # Format multiset by per_week share, arranged: no adjacent repeat,
    # flagship gap <= 2 days, Friday (index 4) flagship for weekend ritual.
    bag: list[str] = []
    for fmt, spec in FORMATS.items():
        bag += [fmt] * spec["per_week"]
    assert len(bag) == 7
    for _ in range(500):
        rng.shuffle(bag)
        if bag[4] != "todays_wish":
            continue
        if any(bag[i] == bag[i + 1] for i in range(6)):
            continue
        flagship_days = [i for i, f in enumerate(bag) if f == "todays_wish"]
        if max(b - a for a, b in zip(flagship_days, flagship_days[1:])) > 3:
            continue
        break
    else:  # deterministic fallback arrangement
        bag = ["todays_wish", "guess_the_backwards", "dadis_story",
               "guess_the_backwards", "todays_wish", "festival_wish",
               "todays_wish"]

    slots, used_settings = [], []
    for i, fmt in enumerate(bag):
        setting = settings[i % len(settings)]
        if used_settings and setting == used_settings[-1]:
            setting = settings[(i + 1) % len(settings)]
        used_settings.append(setting)
        spec = FORMATS[fmt]
        slots.append({
            "day_index": i, "format": fmt, "format_title": spec["title"],
            "wish": wishes[i], "setting": setting,
            "hook_pattern": hooks[i % len(hooks)],
            "min_seconds": spec["min_seconds"], "max_seconds": spec["max_seconds"],
            "ember": spec["ember"], "architecture": list(spec["architecture"]),
            "production_ready": False, "publisher_eligible": False,
        })
    return {"enabled": True, "seed": seed, "slots": slots,
            "publisher_eligible": False}

# ---------------------------------------------------------------------------
# Pilot episode (fully authored as data)
# ---------------------------------------------------------------------------

def _beat(name, seconds, narration, visual, camera, sfx=None, speaker="narrator"):
    return {"beat": name, "seconds": seconds, "narration": narration,
            "speaker": speaker, "scene_intent": visual, "camera": camera,
            "sfx": sfx or []}


PILOT = {
    "episode_id": "banyan-s01e01",
    "format": "todays_wish",
    "title": "He Wished for Gold Coins | Backwards Banyan",
    "hook_spoken": "This tree grants wishes backwards. He wished for gold.",
    "hook_on_screen": "HE WISHED FOR GOLD",
    "wish": "coins that never run out",
    "setting": "banyan square",
    "hook_pattern": "statement",
    "comment_prompt": "What would YOU wish for, knowing it comes true backwards?",
    "beats": [
        _beat("hook", 3.5,
              "This tree grants wishes backwards. He wished for gold.",
              "Frame 0: golden wish-leaf mid-fall, potter Bhola under vast banyan, pot of coins glowing; geometric border, sunset palette.",
              "push-in on leaf", ["wish-leaf chime"]),
        _beat("wish", 7.0,
              "Bhola the potter was tired of empty pockets, so he whispered, "
              "give me coins that never run out.",
              "Bhola silhouette with clay pot prop kneels at trunk doorway; Kalu crow watches from aerial roots, turmeric tail feather visible.",
              "slow pan right"),
        _beat("backwards_lands", 7.0,
              "The leaf flipped. His coins turned into ripe mangoes. "
              "Every single one. Even the ones in his pocket.",
              "Wish-leaf flips, palette inverts, coins morph to mangoes spilling from pot and pocket; gravity tilt, peacock head-tilt.",
              "shake on reveal", ["inversion whoosh", "crow caw"]),
        _beat("chaos", 12.0,
              "By noon, the whole village wanted his mangoes. By evening, "
              "Bhola had sold more fruit than pots in ten years. "
              "But the mangoes kept coming. His house filled. His roof filled.",
              "Montage: queue at potter's lane, mangoes stacking to roof, Kalu stealing one, villagers trading happily; diyas lit as dusk falls.",
              "parallax drift, three cuts"),
        _beat("dadi_proverb", 9.0,
              "Dadi Kamla laughed. Child, she said, a coin sits in a box. "
              "A mango feeds a street. The tree heard you better than you heard yourself.",
              "Dadi seated silhouette, turmeric dupatta, diya row; peacock fan opens behind her at the proverb; Bhola sheepish, holding mango.",
              "push-in on Dadi", ["diya flame puff"], speaker="dadi_kamla"),
        _beat("echo", 6.5,
              "Tomorrow, Kalu the crow wishes first. He wants a bigger beak. "
              "What could go wrong?",
              "Kalu proud on branch, golden leaf budding above him; river bend glints; border pattern closes like a curtain.",
              "whip to Kalu, hold", ["crow caw"]),
    ],
    "production_ready": False,
    "publisher_eligible": False,
}


def pilot_captions() -> list[dict]:
    """Timed captions derived from pilot beats (<=7 words per card)."""
    cards, t = [], 0.0
    for beat in PILOT["beats"]:
        words = beat["narration"].split()
        chunks = [" ".join(words[i:i + 7]) for i in range(0, len(words), 7)]
        per = beat["seconds"] / max(len(chunks), 1)
        for chunk in chunks:
            cards.append({"start": round(t, 2), "end": round(t + per, 2),
                          "text": chunk, "beat": beat["beat"]})
            t += per
    return cards


# ---------------------------------------------------------------------------
# Season 1 arc — 12 original wishes (no deities, no copied mythology)
# ---------------------------------------------------------------------------

SEASON_1 = (
    {"ep": 1, "format": "todays_wish", "wisher": "Bhola the potter",
     "wish": "coins that never run out",
     "backwards": "coins become mangoes; fruit stall outsells pots",
     "proverb": "A coin sits in a box. A mango feeds a street.",
     "setting": "banyan square", "hook_pattern": "statement"},
    {"ep": 2, "format": "guess_the_backwards", "wisher": "Kalu the crow",
     "wish": "a bigger beak",
     "backwards": "beak grows so large he cannot fly; must ask sparrows for lifts",
     "proverb": "Pride is heavy luggage for small wings.",
     "setting": "mango orchard", "hook_pattern": "crow_regret"},
    {"ep": 3, "format": "todays_wish", "wisher": "Sarla the schoolteacher",
     "wish": "a voice everyone obeys",
     "backwards": "everyone obeys — including the river, the goats and the school bell, all at once",
     "proverb": "A voice that commands everything commands nothing well.",
     "setting": "school veranda", "hook_pattern": "consequence_first"},
    {"ep": 4, "format": "dadis_story", "wisher": "young Dadi (flashback)",
     "wish": "to hear what animals say",
     "backwards": "animals hear her thoughts instead; the buffalo repeats them loudly",
     "proverb": "Ears are doors; keep one shut for your own thoughts.",
     "setting": "paddy bund", "hook_pattern": "dadi_warning"},
    {"ep": 5, "format": "todays_wish", "wisher": "Ramu the ferryman",
     "wish": "the river to bring gifts",
     "backwards": "river flows uphill carrying everyone's lost things back to them",
     "proverb": "What the river returns, the heart must be ready to receive.",
     "setting": "ferry ghat", "hook_pattern": "impossible_sight"},
    {"ep": 6, "format": "guess_the_backwards", "wisher": "Meera the weaver",
     "wish": "hands that never tire",
     "backwards": "hands keep weaving in her sleep; a sari long enough to shade the haat",
     "proverb": "Rest is also a thread in the cloth.",
     "setting": "weekly haat ground", "hook_pattern": "number"},
    {"ep": 7, "format": "todays_wish", "wisher": "Jagan the landlord's son",
     "wish": "a house taller than the banyan",
     "backwards": "house sinks into a cool stepwell home everyone envies in summer",
     "proverb": "Height is seen; depth is felt.",
     "setting": "old stepwell", "hook_pattern": "statement"},
    {"ep": 8, "format": "festival_wish", "wisher": "the whole village",
     "wish": "the brightest festival night ever",
     "backwards": "every diya lights the sky instead; stars come down to watch",
     "proverb": "Light shared is light doubled.",
     "setting": "banyan square", "hook_pattern": "impossible_sight"},
    {"ep": 9, "format": "todays_wish", "wisher": "Anu the goatherd",
     "wish": "neighbours who never borrow",
     "backwards": "neighbours give instead, endlessly; her yard becomes the village store",
     "proverb": "A closed door and an open hand cannot share a house.",
     "setting": "potter's lane", "hook_pattern": "consequence_first"},
    {"ep": 10, "format": "guess_the_backwards", "wisher": "Kalu the crow",
     "wish": "to run faster than the wind",
     "backwards": "wind runs from him; he must walk everywhere, and discovers every shortcut",
     "proverb": "Slow feet find what fast wings miss.",
     "setting": "river bend", "hook_pattern": "crow_regret"},
    {"ep": 11, "format": "dadis_story", "wisher": "Dadi Kamla herself",
     "wish": "to forget every sorrow",
     "backwards": "sorrows become stories she tells so well the village heals laughing",
     "proverb": "A sorrow told kindly becomes a lamp for others.",
     "setting": "village well", "hook_pattern": "dadi_warning"},
    {"ep": 12, "format": "todays_wish", "wisher": "everyone, together",
     "wish": "one wish with no backwards",
     "backwards": "the banyan grants it forwards — and it is simply rain, on time, for all",
     "proverb": "Ask together, and even backwards comes out right.",
     "setting": "banyan square", "hook_pattern": "statement"},
)

# ---------------------------------------------------------------------------
# Validator (fail-closed)
# ---------------------------------------------------------------------------

def _words(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))


def validate_episode(ep: dict) -> dict:
    """Validate an authored episode dict; grants no approval."""
    failures: list[str] = []
    fmt = FORMATS.get(ep.get("format", ""))
    if fmt is None:
        failures.append(f"unknown_format:{ep.get('format')}")
        fmt = {"min_seconds": 0, "max_seconds": 0, "architecture": ()}
    beats = ep.get("beats") or []
    names = [b.get("beat") for b in beats]
    if names != list(fmt["architecture"]):
        failures.append(f"architecture_mismatch:{names}")
    total = sum(float(b.get("seconds", 0)) for b in beats)
    if not (fmt["min_seconds"] <= total <= fmt["max_seconds"]):
        failures.append(f"duration_out_of_band:{total:.1f}")
    hook = ep.get("hook_spoken", "")
    if beats and beats[0].get("narration") != hook:
        failures.append("hook_not_frame0_narration")
    if _words(hook) > 14:
        failures.append("hook_too_long")
    if _words(ep.get("hook_on_screen", "")) > 7:
        failures.append("hook_on_screen_too_long")
    if "?" in hook:
        failures.append("hook_must_be_statement")
    title = ep.get("title", "")
    if not (10 <= len(title) <= 60):
        failures.append("title_length")
    sfx_total = sum(len(b.get("sfx") or []) for b in beats)
    if sfx_total > SOUND_IDENTITY["sfx_cap_per_episode"]:
        failures.append(f"sfx_over_cap:{sfx_total}")
    for b in beats:
        est = _words(b.get("narration", "")) / WORDS_PER_SECOND
        if est > float(b.get("seconds", 0)) * 1.35:
            failures.append(f"narration_overruns_beat:{b.get('beat')}")
        if not b.get("scene_intent") or not b.get("camera"):
            failures.append(f"missing_visual_intent:{b.get('beat')}")
    blob = json.dumps(ep).lower()
    for term in BANNED_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", blob):
            failures.append(f"banned_term:{term}")
    if not ep.get("comment_prompt"):
        failures.append("missing_comment_prompt")
    if ep.get("production_ready") or ep.get("publisher_eligible"):
        failures.append("self_approval_forbidden")
    return {"valid": not failures, "failures": failures,
            "total_seconds": round(total, 1), "sfx_total": sfx_total,
            "publisher_eligible": False}


def validate_season(season=SEASON_1) -> dict:
    failures: list[str] = []
    wishes = [e["wish"] for e in season]
    if len(set(wishes)) != len(wishes):
        failures.append("duplicate_wish")
    for a, b in zip(season, season[1:]):
        if a["format"] == b["format"]:
            failures.append(f"adjacent_format_repeat:ep{b['ep']}")
        if a["hook_pattern"] == b["hook_pattern"]:
            failures.append(f"adjacent_hook_repeat:ep{b['ep']}")
    blob = json.dumps(list(season)).lower()
    for term in BANNED_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", blob):
            failures.append(f"banned_term:{term}")
    return {"valid": not failures, "failures": failures,
            "episodes": len(season), "publisher_eligible": False}


def catalog(enabled: bool | None = None) -> list[dict]:
    """Season episodes as planning dicts; [] when lane off."""
    if not lane_enabled(enabled):
        return []
    return [{**e, "lane": "backwards_banyan", "production_ready": False,
             "publisher_eligible": False} for e in SEASON_1]


if __name__ == "__main__":
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else "pilot"
    if cmd == "week":
        print(json.dumps(plan_week(sys.argv[2] if len(sys.argv) > 2 else "seed",
                                   enabled=True), indent=2))
    elif cmd == "season":
        print(json.dumps({"season": list(SEASON_1),
                          "validation": validate_season()}, indent=2))
    else:
        print(json.dumps({"pilot": PILOT, "captions": pilot_captions(),
                          "validation": validate_episode(PILOT)}, indent=2))
