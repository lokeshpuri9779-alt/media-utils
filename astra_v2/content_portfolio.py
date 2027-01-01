"""RAYVAN content portfolio: flagship story + non-story pillars, weekly planner.

Lokesh chose Concept C "The Backwards Banyan" as the flagship, then asked
"why stories only" -- this module is the broader portfolio around it: the
Banyan stays the identity anchor (3 of 7 uploads) while what-if, facts,
quiz, ranking, science, comedy, process, geography, psychology and visual
puzzles rotate through the remaining slots so consecutive uploads never
look, sound or feel the same.

Design contract (see docs/CONTENT_PORTFOLIO.md for the editorial detail):

* Pure stdlib, deterministic: same ``seed`` + same ``history`` -> same plan.
* Opt-in: integrators must check :func:`portfolio_enabled`
  (``ASTRA_PORTFOLIO=1``). Planning never publishes anything.
* ``publisher_eligible`` is always ``False`` on every slot. This module
  plans; it never bypasses quota, copyright or publication approvals.
* Retired lanes stay retired: there is no money lane and no trending lane,
  and :func:`validate_week` rejects them by name if they ever reappear.
* Factual pillars carry ``source_required=True`` on the pillar and
  ``source_check_required=True`` on every planned slot. A slot whose fact
  check has not happened must not be produced, let alone published.
* No AI expert personas: no pillar gives health, money or legal advice;
  psychology is perception/social tricks only, with no medical claims.

The flagship pillar (``banyan_story``) is a *reference* to the series built
separately as ``backwards_banyan.py`` -- this module deliberately does not
duplicate that implementation, it only reserves its slots in the week.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from collections import Counter

__all__ = [
    "STYLE_PACKS",
    "RETIRED_LANES",
    "PILLARS",
    "PILLAR_BY_ID",
    "FLAGSHIP_ID",
    "QUIZ_FAMILY",
    "portfolio_enabled",
    "flagship_target",
    "cap_for",
    "plan_week",
    "validate_week",
    "main",
]

ENV_FLAG = "ASTRA_PORTFOLIO"

# Style packs from the variety track (astra_v2/variety.py). Named here so the
# portfolio can be validated standalone; the renderer owns the palettes.
STYLE_PACKS = (
    "flat_vector",
    "paper_cut",
    "neon_night",
    "watercolour",
    "comic_halftone",
    "minimal_silhouette",
    "retro_poster",
    "storybook_3d",
)

# Nine-lane planner decision: money and trending are RETIRED for policy
# reasons. The portfolio must not resurrect them under a new name.
RETIRED_LANES = ("money", "trending")

FLAGSHIP_ID = "banyan_story"

# Pillars that share the guess-and-reveal mechanic. Two of these back to
# back reads as a quiz channel, so the planner never schedules them
# consecutively (the flagship's internal "Guess the Backwards" format is a
# story format, not a quiz-family pillar).
QUIZ_FAMILY = frozenset({"guess_quiz", "optical_visual_puzzles"})

# RAYVAN identity palette (Concept C). Every pillar keeps at least the
# border/motif layer in these colours even when its style pack differs.
IDENTITY_PALETTE = {
    "sunset": "#FFAA50",
    "banyan_green": "#2E8C46",
    "sindoor": "#C8323C",
    "turmeric": "#FFBE3C",
    "river": "#46AAC8",
    "cream": "#FFF6E8",
}


def _pillar(pid, name, family, weight, cap_7, cap_14, length, styles,
            hooks, factual, identity_device, role, formats):
    return {
        "id": pid,
        "name": name,
        "family": family,
        # Relative selection weight for non-flagship slots (flagship count
        # is fixed by flagship_target, its weight is informational).
        "weight": weight,
        # Hard caps: maximum slots in a 7-upload / 14-upload week.
        "cap_per_week_7": cap_7,
        "cap_per_week_14": cap_14,
        "length_seconds": {"min": length[0], "max": length[1]},
        "style_packs": list(styles),
        "hook_types": list(hooks),
        "factual": factual,
        # Factual pillars may not be produced without a source check.
        "source_required": factual,
        "identity_device": identity_device,
        "monetisation_role": role,
        "formats": list(formats),
    }


PILLARS = (
    _pillar(
        FLAGSHIP_ID, "The Backwards Banyan (flagship story)", "story",
        weight=30, cap_7=3, cap_14=6, length=(25, 50),
        styles=("paper_cut", "flat_vector", "retro_poster"),
        hooks=("wish_statement", "regret_statement", "proverb_tease"),
        factual=False,
        identity_device="wish_leaf_full",
        role="subscribers + identity",
        formats=("todays_wish", "guess_the_backwards", "dadis_story",
                 "festival_wish"),
    ),
    _pillar(
        "what_if", "What If...?", "factual", weight=10, cap_7=2, cap_14=3,
        length=(35, 50),
        styles=("flat_vector", "minimal_silhouette", "neon_night"),
        hooks=("impossible_statement", "scale_shock", "countdown_clock"),
        factual=True,
        identity_device="wish_leaf_whatif",
        role="watch_time + reach (global/RPM geography)",
        formats=("one_change_escalation", "india_what_if"),
    ),
    _pillar(
        "sounds_fake_facts", "Sounds Fake, But True", "factual", weight=9,
        cap_7=2, cap_14=3, length=(28, 40),
        styles=("comic_halftone", "flat_vector", "retro_poster"),
        hooks=("sounds_fake_statement", "number_shock", "named_place_shock"),
        factual=True,
        identity_device="leaf_stamp_true",
        role="reach + shares",
        formats=("single_fact_proof", "three_facts_one_fake"),
    ),
    _pillar(
        "guess_quiz", "Guess Before Kalu", "quiz", weight=5,
        cap_7=1, cap_14=2, length=(25, 35),
        styles=("flat_vector", "comic_halftone", "neon_night"),
        hooks=("three_options_freeze", "bigger_or_smaller", "spot_the_lie"),
        factual=True,
        identity_device="kalu_freeze_frame",
        role="comments + replays",
        formats=("three_option_guess", "scale_guess"),
    ),
    _pillar(
        "ranking_countdown", "Ranking / Countdown", "factual", weight=7,
        cap_7=1, cap_14=2, length=(35, 50),
        styles=("retro_poster", "flat_vector", "comic_halftone"),
        hooks=("number_one_tease", "worst_first", "you_ranked_it_wrong"),
        factual=True,
        identity_device="leaf_rank_cards",
        role="watch_time (countdown completion) + comments",
        formats=("top_5_countdown", "ranked_by_size_or_age"),
    ),
    _pillar(
        "science_visualised", "Science, Visualised", "factual", weight=9,
        cap_7=2, cap_14=3, length=(35, 50),
        styles=("minimal_silhouette", "neon_night", "flat_vector"),
        hooks=("invisible_made_visible", "inside_the_thing", "scale_zoom"),
        factual=True,
        identity_device="leaf_cross_section",
        role="watch_time + saves (global/RPM geography)",
        formats=("cross_section_tour", "zoom_ladder"),
    ),
    _pillar(
        "comedy_skits", "Comedy Skits (Kalu & Co.)", "comedy", weight=8,
        cap_7=2, cap_14=3, length=(25, 40),
        styles=("flat_vector", "comic_halftone", "storybook_3d"),
        hooks=("one_tiny_lie", "regret_statement", "absurd_object"),
        factual=False,
        identity_device="kalu_cameo_lead",
        role="reach + shares (sound-off friendly)",
        formats=("tiny_lie_big_mess", "kalu_tries_it"),
    ),
    _pillar(
        "satisfying_process", "Satisfying Process / How It Works", "factual",
        weight=7, cap_7=1, cap_14=2, length=(30, 45),
        styles=("paper_cut", "minimal_silhouette", "watercolour"),
        hooks=("watch_it_become", "hidden_steps", "loop_perfect"),
        factual=True,
        identity_device="leaf_process_steps",
        role="watch_time + loops/replays",
        formats=("raw_to_finished", "inside_the_machine"),
    ),
    _pillar(
        "geography_india_wonders", "Geography / India Wonders", "factual",
        weight=8, cap_7=2, cap_14=3, length=(28, 45),
        styles=("watercolour", "retro_poster", "flat_vector"),
        hooks=("named_place_shock", "map_morph", "shouldnt_exist"),
        factual=True,
        identity_device="leaf_map_pin",
        role="India reach + diaspora shares",
        formats=("place_that_shouldnt_exist", "map_morph_tour"),
    ),
    _pillar(
        "psychology_tricks", "Psychology Tricks (no medical claims)",
        "factual", weight=6, cap_7=1, cap_14=2, length=(30, 45),
        styles=("minimal_silhouette", "paper_cut", "neon_night"),
        hooks=("your_brain_just_did_it", "try_it_now", "named_effect"),
        factual=True,
        identity_device="dadi_knowing_look",
        role="comments + saves",
        formats=("try_it_on_yourself", "named_effect_demo"),
    ),
    _pillar(
        "optical_visual_puzzles", "Optical / Visual Puzzles", "quiz",
        weight=5, cap_7=1, cap_14=2, length=(20, 35),
        styles=("minimal_silhouette", "neon_night", "comic_halftone"),
        hooks=("stare_and_see", "count_them_all", "which_is_bigger"),
        factual=False,
        identity_device="wish_leaf_illusion",
        role="replays + comments",
        formats=("illusion_reveal", "count_the_hidden"),
    ),
)

PILLAR_BY_ID = {p["id"]: p for p in PILLARS}

# Sub-ranges where a format is tighter than its pillar (flagship formats
# have distinct lengths; other formats use the pillar range).
FORMAT_LENGTHS = {
    "todays_wish": (38, 50),
    "guess_the_backwards": (25, 35),
    "dadis_story": (38, 50),
    "festival_wish": (35, 50),
}

# Flagship slot templates: positions of the flagship in the week. Chosen by
# seed so the flagship rhythm itself does not become a metronome, while
# flagship episodes are always separated by at least one other pillar.
_FLAGSHIP_TEMPLATES = {
    7: ((0, 2, 4), (0, 2, 5), (1, 3, 5), (0, 3, 5)),
    14: ((0, 3, 6, 9, 12), (0, 2, 5, 8, 11), (1, 4, 6, 9, 12),
         (0, 3, 5, 8, 11)),
}


def portfolio_enabled(env=None):
    """True only when the opt-in flag is exactly ``ASTRA_PORTFOLIO=1``."""
    env = os.environ if env is None else env
    return env.get(ENV_FLAG) == "1"


def flagship_target(uploads):
    """Exact flagship slots for a week of ``uploads`` (3/7, 5/14)."""
    if uploads <= 0:
        raise ValueError("uploads must be positive")
    if uploads in _FLAGSHIP_TEMPLATES:
        return len(_FLAGSHIP_TEMPLATES[uploads][0])
    # Generic weeks: flagship-heavy but never a majority, never adjacent.
    return max(1, min(uploads // 2, round(uploads * 3 / 7)))


def cap_for(pillar, uploads):
    """Hard cap for ``pillar`` (dict or id) in a week of ``uploads``."""
    if isinstance(pillar, str):
        pillar = PILLAR_BY_ID[pillar]
    if uploads <= 7:
        return pillar["cap_per_week_7"]
    if uploads <= 14:
        return pillar["cap_per_week_14"]
    # Beyond the designed sizes, scale the 14/week cap proportionally.
    return max(1, round(pillar["cap_per_week_14"] * uploads / 14))


def _history_list(history):
    """Normalise history to a list of dicts, oldest first."""
    if not history:
        return []
    out = []
    for entry in history:
        if isinstance(entry, str):
            out.append({"pillar": entry})
        elif isinstance(entry, dict):
            out.append(entry)
        else:
            raise TypeError("history entries must be pillar ids or dicts")
    return out


def _weighted_sample_without_replacement(rng, items, weights, count):
    pool = list(zip(items, weights))
    chosen = []
    while pool and len(chosen) < count:
        total = sum(w for _, w in pool)
        roll = rng.random() * total
        acc = 0.0
        for idx, (item, weight) in enumerate(pool):
            acc += weight
            if roll <= acc:
                chosen.append(item)
                del pool[idx]
                break
        else:  # pragma: no cover - float edge
            chosen.append(pool.pop()[0])
    return chosen


def _pick_avoiding(rng, options, avoid):
    """Seeded pick from options, hard-avoiding ``avoid`` when possible."""
    fresh = [o for o in options if o not in avoid]
    return rng.choice(fresh if fresh else list(options))


def plan_week(seed=0, history=None, uploads=7):
    """Plan one week deterministically.

    ``seed``: int/str seed. ``history``: previous slots oldest-first, as
    pillar ids or slot dicts (``pillar``/``style_pack``/``hook_type``);
    recent pillars are down-weighted and recent styles/hooks are avoided.
    ``uploads``: 7 (default, flagship-heavy) or 14; other sizes work with
    scaled targets/caps.

    Returns a list of slot dicts. Every slot has
    ``publisher_eligible=False``; factual slots have
    ``source_check_required=True``. Planning is not publishing: callers must
    still pass the normal quota/copyright/approval gates, and should only
    use the portfolio at all when :func:`portfolio_enabled` is true.
    """
    if uploads <= 0:
        raise ValueError("uploads must be positive")
    rng = random.Random("astra-portfolio:%s:%s" % (seed, uploads))
    hist = _history_list(history)
    recent_pillars = [h.get("pillar") for h in hist[-6:]]
    recent_styles = {h.get("style_pack") for h in hist[-2:]} - {None}
    recent_hooks = {h.get("hook_type") for h in hist[-2:]} - {None}

    n_flagship = flagship_target(uploads)
    n_other = uploads - n_flagship

    # --- choose the non-flagship pillars ---------------------------------
    # Distinct pillars within the week (caps would allow a repeat for some,
    # but variety is the point); recently-used pillars are down-weighted so
    # the rotation cycles through all ten over ~2-3 weeks at 7/week.
    others = [p for p in PILLARS if p["id"] != FLAGSHIP_ID]
    weights = []
    history_pillars = [h.get("pillar") for h in hist]
    for pillar in others:
        weight = float(pillar["weight"])
        # Stronger penalty the more recently / often it appeared.
        for age, seen in enumerate(reversed(recent_pillars)):
            if seen == pillar["id"]:
                weight *= 0.22 if age < 3 else 0.55
        # Coverage pressure: pillars missing from the supplied history are
        # boosted so low-weight pillars (quiz, puzzles) still rotate in
        # instead of starving behind what-if/science.
        if history_pillars and pillar["id"] not in history_pillars:
            weight *= 2.5
        elif history_pillars and pillar["id"] not in recent_pillars:
            weight *= 1.4
        weights.append(weight)
    chosen = _weighted_sample_without_replacement(
        rng, others, weights, min(n_other, len(others)))
    # Only reachable for uploads > 15: top up respecting caps.
    counts = Counter(p["id"] for p in chosen)
    while len(chosen) < n_other:
        room = [p for p in others if counts[p["id"]] < cap_for(p, uploads)]
        if not room:
            raise ValueError("uploads=%d exceeds portfolio caps" % uploads)
        pick = rng.choice(room)
        chosen.append(pick)
        counts[pick["id"]] += 1

    # --- order the week ---------------------------------------------------
    templates = _FLAGSHIP_TEMPLATES.get(uploads)
    if templates:
        flagship_slots = set(rng.choice(templates))
    else:
        step = uploads / float(n_flagship)
        flagship_slots = {int(i * step) for i in range(n_flagship)}

    # Order non-flagship pillars so quiz-family pillars are never adjacent
    # to each other (flagship slots also act as separators). Backtracking
    # over a seeded shuffle; distinctness already prevents same-pillar
    # adjacency except in the uploads>15 top-up case, which is also checked.
    fill = list(chosen)
    rng.shuffle(fill)
    ordered_fill = []

    def _fill_ok(candidate, prev_pillar_id):
        if candidate["id"] == prev_pillar_id:
            return False
        if (candidate["id"] in QUIZ_FAMILY
                and prev_pillar_id in QUIZ_FAMILY):
            return False
        return True

    def _backtrack(remaining, prev_pillar_id):
        if not remaining:
            return True
        for idx, candidate in enumerate(remaining):
            if not _fill_ok(candidate, prev_pillar_id):
                continue
            ordered_fill.append(candidate)
            if _backtrack(remaining[:idx] + remaining[idx + 1:],
                          candidate["id"]):
                return True
            ordered_fill.pop()
        return False

    # The previous pillar for the first fill slot is whatever precedes it;
    # flagship separators reset adjacency, so a single pass with prev=None
    # is conservative (it also forbids quiz pillars separated only by the
    # flagship... no: it forbids consecutive quiz in fill order, which is
    # stricter than needed and therefore always safe).
    if not _backtrack(fill, None):  # pragma: no cover - defensive
        ordered_fill = fill

    # --- build slots -------------------------------------------------------
    plan = []
    fill_iter = iter(ordered_fill)
    prev_style = prev_hook = None
    for slot_index in range(uploads):
        if slot_index in flagship_slots:
            pillar = PILLAR_BY_ID[FLAGSHIP_ID]
        else:
            pillar = next(fill_iter)
        style = _pick_avoiding(
            rng, pillar["style_packs"],
            {prev_style} | (recent_styles if slot_index == 0 else set()))
        hook = _pick_avoiding(
            rng, pillar["hook_types"],
            {prev_hook} | (recent_hooks if slot_index == 0 else set()))
        fmt = rng.choice(pillar["formats"])
        lo, hi = FORMAT_LENGTHS.get(
            fmt, (pillar["length_seconds"]["min"],
                  pillar["length_seconds"]["max"]))
        plan.append({
            "slot": slot_index,
            "pillar": pillar["id"],
            "pillar_name": pillar["name"],
            "family": pillar["family"],
            "format": fmt,
            "hook_type": hook,
            "style_pack": style,
            "target_seconds": rng.randint(lo, hi),
            "factual": pillar["factual"],
            "source_required": pillar["source_required"],
            "source_check_required": pillar["source_required"],
            "identity_device": pillar["identity_device"],
            "publisher_eligible": False,
        })
        prev_style, prev_hook = style, hook
    return plan


def validate_week(plan, uploads=None):
    """Fail-closed validation. Returns a list of error strings ([] = valid).

    Checks: known/retired pillars, flagship share, per-pillar caps, no
    adjacent same pillar, quiz-family never consecutive, style/hook/length
    within the pillar spec, factual slots carry the source-check flag,
    identity device matches, and nothing is publisher-eligible.
    """
    errors = []
    if not isinstance(plan, (list, tuple)) or not plan:
        return ["plan must be a non-empty list of slots"]
    uploads = len(plan) if uploads is None else uploads
    if len(plan) != uploads:
        errors.append("plan has %d slots, expected %d" % (len(plan), uploads))

    counts = Counter()
    prev = None
    for index, slot in enumerate(plan):
        where = "slot %d" % index
        if not isinstance(slot, dict):
            errors.append("%s: not a dict" % where)
            prev = None
            continue
        pid = slot.get("pillar")
        if pid in RETIRED_LANES:
            errors.append("%s: retired lane %r must not be resurrected"
                          % (where, pid))
            prev = slot
            continue
        pillar = PILLAR_BY_ID.get(pid)
        if pillar is None:
            errors.append("%s: unknown pillar %r" % (where, pid))
            prev = slot
            continue
        counts[pid] += 1
        if slot.get("publisher_eligible") is not False:
            errors.append("%s: publisher_eligible must be False" % where)
        if slot.get("style_pack") not in pillar["style_packs"]:
            errors.append("%s: style_pack %r not allowed for %s"
                          % (where, slot.get("style_pack"), pid))
        if slot.get("hook_type") not in pillar["hook_types"]:
            errors.append("%s: hook_type %r not allowed for %s"
                          % (where, slot.get("hook_type"), pid))
        seconds = slot.get("target_seconds")
        lo, hi = pillar["length_seconds"]["min"], pillar["length_seconds"]["max"]
        if not isinstance(seconds, (int, float)) or not lo <= seconds <= hi:
            errors.append("%s: target_seconds %r outside %d-%d for %s"
                          % (where, seconds, lo, hi, pid))
        if pillar["factual"]:
            if slot.get("source_required") is not True:
                errors.append("%s: factual pillar %s missing source_required"
                              % (where, pid))
            if slot.get("source_check_required") is not True:
                errors.append(
                    "%s: factual pillar %s missing source_check_required"
                    % (where, pid))
        if slot.get("identity_device") != pillar["identity_device"]:
            errors.append("%s: identity_device %r != %r for %s"
                          % (where, slot.get("identity_device"),
                             pillar["identity_device"], pid))
        if prev is not None:
            prev_pid = prev.get("pillar")
            if prev_pid == pid:
                errors.append("%s: adjacent same pillar %s" % (where, pid))
            if pid in QUIZ_FAMILY and prev_pid in QUIZ_FAMILY:
                errors.append("%s: quiz-family pillars consecutive (%s after %s)"
                              % (where, pid, prev_pid))
        prev = slot

    for pid, count in counts.items():
        cap = cap_for(pid, uploads)
        if count > cap:
            errors.append("pillar %s appears %d times, cap is %d"
                          % (pid, count, cap))
    expected_flagship = flagship_target(uploads)
    if counts.get(FLAGSHIP_ID, 0) != expected_flagship:
        errors.append("flagship %s appears %d times, expected %d of %d"
                      % (FLAGSHIP_ID, counts.get(FLAGSHIP_ID, 0),
                         expected_flagship, uploads))
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="content_portfolio",
        description="RAYVAN content portfolio planner (opt-in, plan-only).")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("pillars", help="print pillar definitions as JSON")

    plan_parser = sub.add_parser("plan", help="print a weekly plan as JSON")
    plan_parser.add_argument("--seed", default="0")
    plan_parser.add_argument("--uploads", type=int, default=7)
    plan_parser.add_argument(
        "--history", default="",
        help="comma-separated recent pillar ids, oldest first")

    validate_parser = sub.add_parser(
        "validate", help="validate a plan JSON file (or - for stdin)")
    validate_parser.add_argument("path")

    args = parser.parse_args(argv)

    if args.command == "pillars":
        print(json.dumps({
            "style_packs": list(STYLE_PACKS),
            "retired_lanes": list(RETIRED_LANES),
            "identity_palette": IDENTITY_PALETTE,
            "pillars": list(PILLARS),
        }, indent=2))
        return 0

    if args.command == "plan":
        if not portfolio_enabled():
            print("portfolio is opt-in: set %s=1 to plan a week" % ENV_FLAG,
                  file=sys.stderr)
            return 2
        history = [h.strip() for h in args.history.split(",") if h.strip()]
        try:
            seed = int(args.seed)
        except ValueError:
            seed = args.seed
        plan = plan_week(seed=seed, history=history, uploads=args.uploads)
        errors = validate_week(plan)
        print(json.dumps({"plan": plan, "errors": errors}, indent=2))
        return 1 if errors else 0

    if args.command == "validate":
        raw = sys.stdin.read() if args.path == "-" else open(
            args.path, encoding="utf-8").read()
        data = json.loads(raw)
        plan = data.get("plan", data) if isinstance(data, dict) else data
        errors = validate_week(plan)
        print(json.dumps({"valid": not errors, "errors": errors}, indent=2))
        return 1 if errors else 0

    return 2  # pragma: no cover


if __name__ == "__main__":
    sys.exit(main())
