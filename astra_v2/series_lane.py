"""Cliffhanger-series lane for RAYVAN Shorts (opt-in, additive).

Why this exists
---------------
Monetisation needs subscribers as well as views, and serialised stories are
the cheapest subscriber mechanic a Shorts channel has: every episode ends on
an unresolved beat, so the *next* episode is the payoff.  This module plans a
deterministic 5-7 episode arc, engineers the first-two-seconds hook, and
validates retention structure for the owner's chosen format (45-60 s, 30 fps,
1080x1920) before anything is rendered.

Boundaries (unchanged from the rest of Astra)
---------------------------------------------
* Opt-in only: nothing here runs unless a caller explicitly enables the lane
  (``ASTRA_SERIES_LANE=1`` or ``enabled=True``).  Production defaults, the
  master pipeline, quota/copyright/approval safeguards are untouched.
* This module never renders, uploads, or publishes.  It produces story dicts
  in the same shape as ``free_story_engine.catalog()`` so existing creative /
  quality / publication gates decide publishability exactly as before.
* Every verdict carries ``publisher_eligible: False``.  QA here grants no
  approval, and an episode cannot be marked published without a receipt id.
* No paid APIs, no keys, no network: seeded local templates only (Rs 0).
* Originality is fail-closed: repeated hooks/headlines or near-duplicate
  episode scripts (the inauthentic-content risk) reject the plan.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
from pathlib import Path

LANE_ENV = "ASTRA_SERIES_LANE"
STATE_VERSION = 1
MIN_EPISODES, MAX_EPISODES = 5, 7
TARGET_MIN_SECONDS, TARGET_MAX_SECONDS = 45.0, 60.0
# Narration planning rate shared with story_pacing diagnostics.
WORDS_PER_SECOND = 3.0  # ~180 wpm

# --------------------------------------------------------------------------
# Seeded variation pools.  Variety is an originality control, not decoration:
# hook type, setting, escalation device and cliffhanger device all rotate so
# consecutive episodes never share the same template fingerprint.
# --------------------------------------------------------------------------
_HOOK_FRAMES = (
    ("question", "WHY DID {object} {verb}?", "{protagonist} found {object} {state}, and nobody in {setting} could explain why."),
    ("countdown", "{number} SECONDS LEFT", "{protagonist} had {number} seconds before {object} {verb} for good."),
    ("impossible", "IT SHOULD NOT EXIST", "The {object} in {setting} was doing something {protagonist} knew was impossible."),
    ("warning", "DO NOT OPEN IT", "Someone had carved a warning beside {object}, and {protagonist} had already touched it."),
    ("missing", "IT WAS GONE", "{object} vanished from {setting} overnight, and only {protagonist} noticed."),
    ("reversal", "EVERYTHING WAS WRONG", "{protagonist} believed the story about {object} until the evidence in {setting} said otherwise."),
    ("secret", "THE HIDDEN {object_upper}", "Beneath {setting}, {protagonist} uncovered {object} that was never meant to be found."),
    ("choice", "ONE CHOICE LEFT", "{protagonist} could save {object} or save {setting}, but not both."),
)
_ESCALATIONS = (
    ("obstacle", "The first attempt failed when {obstacle} blocked the way, and the cost of waiting rose sharply."),
    ("clue", "A fresh clue changed everything: {clue}, pointing straight back to {thread}."),
    ("ally", "Help arrived from an unexpected place, but the price was a promise {protagonist} was afraid to keep."),
    ("deadline", "Then the deadline moved closer, and every safe option quietly disappeared."),
    ("mistake", "One wrong step made it worse, and {protagonist} had to undo the damage before anyone saw."),
    ("discovery", "What looked like damage was actually a map, and {protagonist} finally understood {thread}."),
)
_CLIFFHANGERS = (
    ("door", "Just as {protagonist} reached for the answer, something on the other side knocked back."),
    ("voice", "Then a familiar voice spoke from {setting}, saying the one name nobody should know."),
    ("reveal", "The final clue revealed who had hidden {object}, and it was the last person {protagonist} trusted."),
    ("countdown", "The countdown restarted at {number}, and this time it was not stopping."),
    ("choice", "Two doors opened at once, and {protagonist} could only run through one."),
    ("return", "{object} was back exactly where it started, except now it was warm."),
    ("message", "A new message appeared where none could be written: it knew what {protagonist} had just done."),
)
_SETTINGS = ("the old station", "the flooded market", "the clock tower",
             "the night train", "the abandoned lighthouse", "the rooftop garden",
             "the underground library", "the harbour at dawn")
_OBJECTS = ("the brass key", "the silent radio", "the glass seed",
            "the torn map", "the silver bell", "the sealed letter",
            "the wooden compass", "the glowing jar")
_OBSTACLES = ("a locked gate", "rising water", "a watching crowd",
              "a broken bridge", "thick fog", "a guard who asked questions")
_CLUES = ("a footprint that ended mid-step", "a date circled twice",
          "a song only one person knew", "a shadow facing the wrong way",
          "a ticket stub from tomorrow", "a name scratched under paint")
_VERBS = ("start ticking", "light up", "whisper", "move on its own",
          "ring twice", "open by itself")
_STATES = ("still warm", "covered in frost", "humming softly",
           "pointing north", "wet from a dry room", "glowing at the edges")
_INTRO_PHRASES = ("welcome", "in this video", "subscribe", "like and",
                  "hey guys", "today we", "part one of", "episode one of")
_CURIOSITY_CUES = ("why", "how", "what", "who", "never", "nobody", "secret",
                   "hidden", "missing", "impossible", "warning", "gone",
                   "wrong", "left", "seconds", "should not", "do not")


def _seeded(*parts: str) -> random.Random:
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
    return random.Random(int(digest[:16], 16))


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).casefold()).strip("-") or "series"


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", str(text).casefold())


def lane_enabled(explicit: bool | None = None) -> bool:
    """Opt-in gate.  Default off; production behaviour is unchanged."""
    if explicit is not None:
        return bool(explicit)
    return os.environ.get(LANE_ENV, "0") == "1"


# --------------------------------------------------------------------------
# Hook engineering: the first two seconds decide whether a Short lives.
# --------------------------------------------------------------------------
def hook_variants(facts: dict, *, count: int = 3) -> list[dict]:
    """Seeded on-screen hook variants generated from story facts."""
    if not isinstance(facts, dict):
        raise TypeError("facts must be a mapping")
    protagonist = str(facts.get("protagonist") or "Mira").strip()
    setting = str(facts.get("setting") or _SETTINGS[0]).strip()
    obj = str(facts.get("object") or _OBJECTS[0]).strip()
    rng = _seeded("hook", protagonist, setting, obj,
                  str(facts.get("seed") or ""))
    frames = list(_HOOK_FRAMES)
    rng.shuffle(frames)
    variants = []
    for hook_type, headline, speech in frames[:max(1, count)]:
        slots = {"protagonist": protagonist, "setting": setting, "object": obj,
                 "object_upper": obj.upper().replace("THE ", ""),
                 "verb": rng.choice(_VERBS), "state": rng.choice(_STATES),
                 "number": rng.choice((7, 9, 12, 30, 60))}
        variants.append({
            "hook_type": hook_type,
            "on_screen_text": headline.format(**slots),
            "speech": speech.format(**slots),
        })
    return variants


def score_hook(hook: dict) -> dict:
    """Score a first-two-seconds hook.  Hard fails reject regardless of score.

    Checks: on-screen text present and short enough to read in 2 s, a
    curiosity gap (question/cue), mid-action spoken open, a caption headline,
    and no intro/logo/subscribe preamble.
    """
    if not isinstance(hook, dict):
        raise TypeError("hook must be a mapping")
    on_screen = str(hook.get("on_screen_text") or hook.get("headline") or "").strip()
    speech = str(hook.get("speech") or "").strip()
    issues: list[str] = []
    hard: list[str] = []
    score = 0
    if not on_screen:
        hard.append("missing_on_screen_hook_text")
    elif len(_words(on_screen)) > 7:
        issues.append("on_screen_text_too_long_for_two_seconds")
        score += 10
    else:
        score += 25
    lowered = f"{on_screen} {speech}".casefold()
    if "?" in on_screen or any(cue in lowered for cue in _CURIOSITY_CUES):
        score += 25
    else:
        issues.append("no_curiosity_gap")
    if any(phrase in lowered for phrase in _INTRO_PHRASES):
        hard.append("intro_or_subscribe_preamble_in_hook")
    else:
        score += 15
    speech_words = _words(speech)
    if not speech:
        hard.append("missing_hook_narration")
    elif len(speech_words) > 22:
        issues.append("hook_narration_too_long")
        score += 10
    else:
        score += 20
    if hook.get("caption_present", bool(on_screen)):
        score += 15
    else:
        issues.append("caption_missing_in_first_two_seconds")
    passed = not hard and score >= 70
    return {"score": score, "passed": passed, "issues": issues,
            "hard_failures": hard, "publisher_eligible": False}


# --------------------------------------------------------------------------
# Retention structure: 45-60 s, pattern interrupt every ~7-10 s, cliffhanger
# in the final fifth, optional loop-back ending.
# --------------------------------------------------------------------------
def validate_retention(episode: dict) -> dict:
    if not isinstance(episode, dict):
        raise TypeError("episode must be a mapping")
    beats = episode.get("story_beats") or []
    issues: list[str] = []
    if not isinstance(beats, list) or len(beats) < 5:
        return {"passed": False, "issues": ["too_few_beats_for_retention_arc"],
                "total_seconds": 0.0, "publisher_eligible": False}
    durations = []
    for beat in beats:
        raw = beat.get("duration") if isinstance(beat, dict) else None
        if raw is None and isinstance(beat, dict):
            raw = len(_words(beat.get("speech") or "")) / WORDS_PER_SECOND
        durations.append(float(raw or 0.0))
    total = sum(durations)
    if not (TARGET_MIN_SECONDS <= total <= TARGET_MAX_SECONDS):
        issues.append("duration_outside_45_60s_target")
    if durations[0] > 4.0:
        issues.append("hook_beat_longer_than_four_seconds")
    # Pattern interrupts: role change or explicit interrupt flag; the longest
    # stretch without one must stay within ~10 s.
    stretch = durations[0]
    longest = stretch
    roles = [str(b.get("story_beat") or "") for b in beats]
    for i in range(1, len(beats)):
        if roles[i] != roles[i - 1] or beats[i].get("pattern_interrupt"):
            stretch = durations[i]
        else:
            stretch += durations[i]
        longest = max(longest, stretch)
    if longest > 10.5:
        issues.append("pattern_interrupt_gap_over_10s")
    final_roles = roles[-2:]
    if "cliffhanger" not in final_roles and "payoff" not in final_roles:
        issues.append("no_cliffhanger_or_payoff_in_final_beats")
    if episode.get("series_episode") and not episode.get("series_finale") \
            and "cliffhanger" not in roles:
        issues.append("series_episode_without_cliffhanger")
    if not any(b.get("pattern_interrupt") for b in beats[1:-1]):
        issues.append("no_mid_episode_pattern_interrupt")
    return {"passed": not issues, "issues": issues,
            "total_seconds": round(total, 2),
            "longest_stretch_without_interrupt": round(longest, 2),
            "beat_count": len(beats), "publisher_eligible": False}


# --------------------------------------------------------------------------
# Series planner
# --------------------------------------------------------------------------
def plan_series(premise: dict) -> dict:
    """Plan a deterministic cliffhanger series from a premise mapping.

    Required: ``title`` and ``protagonist``.  Optional: ``episodes`` (5-7),
    ``setting``/``object``/``thread`` anchors, ``seed`` for variation.
    Same premise -> same plan (reproducible renders); different seed ->
    different hook/setting/device rotation.
    """
    if not isinstance(premise, dict):
        raise TypeError("premise must be a mapping")
    title = str(premise.get("title") or "").strip()
    protagonist = str(premise.get("protagonist") or "").strip()
    if not title or not protagonist:
        raise ValueError("series_premise_requires_title_and_protagonist")
    episodes_count = premise.get("episodes", 6)
    if isinstance(episodes_count, bool) or not isinstance(episodes_count, int) \
            or not (MIN_EPISODES <= episodes_count <= MAX_EPISODES):
        raise ValueError("series_episodes_must_be_5_to_7")
    seed = str(premise.get("seed") or title)
    rng = _seeded("series", seed, protagonist)
    series_id = "rayvan-series-" + hashlib.sha256(
        f"{seed}\x1f{title}".encode()).hexdigest()[:16]
    thread = str(premise.get("thread") or
                 f"who hid {premise.get('object') or _OBJECTS[0]}").strip()
    settings = list(_SETTINGS)
    rng.shuffle(settings)
    if premise.get("setting"):
        settings.insert(0, str(premise["setting"]).strip())
    hooks = list(_HOOK_FRAMES); rng.shuffle(hooks)
    escalations = list(_ESCALATIONS); rng.shuffle(escalations)
    cliffhangers = list(_CLIFFHANGERS); rng.shuffle(cliffhangers)

    episodes = []
    open_threads = [thread]
    previous_cliffhanger = ""
    for index in range(episodes_count):
        number = index + 1
        finale = number == episodes_count
        setting = settings[index % len(settings)]
        obj = str(premise.get("object") or _OBJECTS[index % len(_OBJECTS)])
        hook_type, headline, hook_speech = hooks[index % len(hooks)]
        slots = {"protagonist": protagonist, "setting": setting, "object": obj,
                 "object_upper": obj.upper().replace("THE ", ""),
                 "verb": rng.choice(_VERBS), "state": rng.choice(_STATES),
                 "number": rng.choice((7, 9, 12, 30, 60)),
                 "obstacle": rng.choice(_OBSTACLES), "clue": rng.choice(_CLUES),
                 "thread": thread}
        if previous_cliffhanger:
            hook_speech = (f"After what happened last time, {protagonist} "
                           f"returned to {setting} before anyone else dared. "
                           + hook_speech.format(**slots))
        else:
            hook_speech = hook_speech.format(**slots)
        esc_a = escalations[index % len(escalations)][1].format(**slots)
        esc_b = escalations[(index + 2) % len(escalations)][1].format(**slots)
        if finale:
            ending_role = "payoff"
            ending_speech = (
                f"At last {protagonist} understood {thread}, and chose to "
                f"share the truth with everyone in {setting} instead of "
                f"keeping {obj} hidden forever.")
            tease = (f"The story of {obj} ends here, but {setting} still "
                     f"keeps one door unopened for whoever comes next.")
        else:
            ending_role = "cliffhanger"
            ending_speech = cliffhangers[index % len(cliffhangers)][1].format(**slots)
            tease = (f"Next episode: {protagonist} follows the trail from "
                     f"{setting}, and the answer about {thread} gets closer.")
        beats = [
            {"headline": headline.format(**slots), "speech": hook_speech,
             "story_beat": "hook", "pattern_interrupt": True},
            {"headline": "IT GOT WORSE", "speech": esc_a,
             "story_beat": "escalation", "pattern_interrupt": False},
            {"headline": "WAIT. LOOK AGAIN", "speech": esc_b,
             "story_beat": "twist", "pattern_interrupt": True},
            {"headline": "THE REAL CLUE",
             "speech": (f"Piece by piece, {protagonist} compared every clue "
                        f"from {setting} and realised the pattern pointed "
                        f"at {thread}, not at {obj} itself."),
             "story_beat": "escalation", "pattern_interrupt": False},
            {"headline": "NO WAY BACK",
             "speech": (f"There was no safe way back now. {protagonist} "
                        f"stepped forward anyway, because leaving {obj} "
                        f"behind would cost far more than the truth."),
             "story_beat": "build", "pattern_interrupt": True},
            {"headline": "TO BE CONTINUED" if not finale else "THE ANSWER",
             "speech": ending_speech, "story_beat": ending_role,
             "pattern_interrupt": True},
            {"headline": "NEXT EPISODE" if not finale else "THE END",
             "speech": tease, "story_beat": "tease",
             "pattern_interrupt": False},
        ]
        for beat in beats:
            beat["visual"] = protagonist
            beat["label"] = beat["headline"]
            beat["sub"] = f"{title.upper()} - EPISODE {number}"
            beat["duration"] = round(
                max(2.0, len(_words(beat["speech"])) / WORDS_PER_SECOND), 2)
        # Normalise to the 45-60 s window by scaling beat durations; speech
        # is the source of truth, durations are the render plan.
        total = sum(b["duration"] for b in beats)
        target = min(TARGET_MAX_SECONDS - 2.0,
                     max(TARGET_MIN_SECONDS + 2.0, total))
        for beat in beats:
            beat["duration"] = round(beat["duration"] * target / total, 2)
        # Hook must land inside the first seconds; no beat may run so long
        # that the pattern-interrupt gap breaks.  Redistribute the excess.
        beats[0]["duration"] = min(beats[0]["duration"], 3.5)
        for beat in beats[1:]:
            beat["duration"] = min(beat["duration"], 9.0)
        deficit = round(target - sum(b["duration"] for b in beats), 2)
        index = 1
        while deficit > 0.01:
            beat = beats[index % len(beats)]
            room = 9.0 - beat["duration"]
            add = min(room, deficit)
            beat["duration"] = round(beat["duration"] + add, 2)
            deficit = round(deficit - add, 2)
            index += 1
            if index > 100:
                break
        ep_title = f"{title} | Ep {number}: {headline.format(**slots).title()}"
        episode = {
            "genre": "fiction", "kind": "series_episode",
            "series_id": series_id, "series_title": title,
            "series_episode": number, "series_episodes_total": episodes_count,
            "series_finale": finale,
            "content_id": "rayvan-series-ep-" + hashlib.sha256(
                f"{series_id}\x1f{number}".encode()).hexdigest()[:16],
            "title": ep_title,
            "hook": headline.format(**slots), "hook_type": hook_type,
            "question": f"What happens next in {title}?",
            "answer": ending_speech,
            "description": (
                f"{title} - Episode {number} of {episodes_count}. "
                f"{'Start from Episode 1 in the series playlist. ' if number > 1 else 'A new RAYVAN series begins - full series playlist on the channel. '}"
                f"{'Finale. ' if finale else 'New episode continues the story - follow for the next part. '}"
                f"#Shorts #Story #Rayvan"),
            "playlist_cue": f"{title} (full series)",
            "continuity": {
                "protagonist": protagonist, "setting": setting,
                "open_threads": list(open_threads),
                "previous_cliffhanger": previous_cliffhanger,
            },
            "story_beats": beats,
            "source": "", "keywords": ["original series", "cliffhanger",
                                       "serialized story"],
            "production_ready": False,  # existing gates decide; never self-approve
        }
        episodes.append(episode)
        previous_cliffhanger = ending_speech
        if not finale:
            open_threads.append(f"episode {number} cliffhanger in {setting}")
    plan = {"series_id": series_id, "title": title,
            "protagonist": protagonist, "episodes": episodes,
            "format": {"width": 1080, "height": 1920, "fps": 30,
                       "target_seconds": [TARGET_MIN_SECONDS, TARGET_MAX_SECONDS]},
            "publisher_eligible": False}
    verdict = validate_series(plan)
    plan["originality"] = verdict
    if not verdict["passed"]:
        raise ValueError(f"series_plan_failed_originality:{verdict['issues']}")
    return plan


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def validate_series(plan: dict) -> dict:
    """Fail-closed originality + structure check across a whole series."""
    if not isinstance(plan, dict):
        raise TypeError("plan must be a mapping")
    episodes = plan.get("episodes") or []
    issues: list[str] = []
    if not (MIN_EPISODES <= len(episodes) <= MAX_EPISODES):
        issues.append("episode_count_outside_5_to_7")
    hooks = [str(e.get("hook") or "").casefold() for e in episodes]
    if len(set(hooks)) != len(hooks):
        issues.append("repeated_episode_hooks")
    hook_types = [e.get("hook_type") for e in episodes]
    if len(set(hook_types)) < min(4, len(episodes)):
        issues.append("hook_types_not_varied")
    settings = [e.get("continuity", {}).get("setting") for e in episodes]
    if any(a == b for a, b in zip(settings, settings[1:])):
        issues.append("consecutive_episodes_same_setting")
    scripts = [set(_words(" ".join(b.get("speech") or ""
                                    for b in e.get("story_beats") or [])))
               for e in episodes]
    for i in range(len(scripts)):
        for j in range(i + 1, len(scripts)):
            if _jaccard(scripts[i], scripts[j]) > 0.65:
                issues.append(f"episodes_{i + 1}_{j + 1}_near_duplicate_script")
    for episode in episodes:
        hook = score_hook({"on_screen_text": episode.get("hook"),
                           "speech": (episode.get("story_beats") or [{}])[0].get("speech"),
                           "caption_present": True})
        if not hook["passed"]:
            issues.append(f"episode_{episode.get('series_episode')}_hook_failed")
        retention = validate_retention(episode)
        if not retention["passed"]:
            issues.append(
                f"episode_{episode.get('series_episode')}_retention:"
                + ",".join(retention["issues"]))
    return {"passed": not issues, "issues": issues,
            "publisher_eligible": False}


# --------------------------------------------------------------------------
# Continuity state + autonomy queue seam.  Episodes are selected strictly in
# order; publishing still goes through every existing gate, and an episode
# can only be recorded published with a verified receipt id.
# --------------------------------------------------------------------------
def new_state(plan: dict) -> dict:
    return {"version": STATE_VERSION, "series_id": plan["series_id"],
            "title": plan["title"],
            "episodes": {str(e["series_episode"]): {"status": "planned",
                                                   "content_id": e["content_id"],
                                                   "receipt_id": None}
                         for e in plan["episodes"]}}


def save_state(path, state: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps(state, ensure_ascii=False, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    tmp.replace(path)


def load_state(path) -> dict:
    """Strict load: corrupt state must never silently restart a series
    (that would re-upload episode 1 and burn quota)."""
    path = Path(path)
    if not path.exists():
        return {}
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"series_state_unreadable:{path}") from exc
    if not isinstance(state, dict) or state.get("version") != STATE_VERSION:
        raise RuntimeError(f"series_state_version_unsupported:{path}")
    return state


def next_episode(plan: dict, state: dict) -> dict | None:
    """First episode not yet published, strictly in series order."""
    records = (state or {}).get("episodes") or {}
    for episode in plan["episodes"]:
        record = records.get(str(episode["series_episode"])) or {}
        if record.get("status") != "published":
            return episode
    return None


def mark_episode(state: dict, episode_number: int, status: str,
                 receipt_id: str | None = None) -> dict:
    if status not in ("planned", "queued", "rendered", "published", "failed"):
        raise ValueError("series_episode_status_invalid")
    if status == "published" and not str(receipt_id or "").strip():
        raise ValueError("series_episode_publish_requires_receipt")
    records = state.setdefault("episodes", {})
    for number in range(1, episode_number):
        prior = records.get(str(number)) or {}
        if status in ("queued", "rendered", "published") \
                and prior.get("status") != "published":
            raise ValueError("series_episodes_must_progress_in_order")
    record = records.setdefault(str(episode_number), {})
    record["status"] = status
    if receipt_id:
        record["receipt_id"] = str(receipt_id)
    return state


def select_for_autonomy(plan: dict, state: dict, *, enabled: bool | None = None,
                        quota_remaining: int = 0,
                        approval_required: bool = True) -> dict | None:
    """Autonomy seam: hand the controller the next episode, or nothing.

    Returns ``None`` when the lane is off or quota is exhausted.  The
    candidate carries the existing approval requirement through unchanged --
    this lane adds no bypass around quota, copyright, or approval gates.
    """
    if not lane_enabled(enabled):
        return None
    if quota_remaining <= 0:
        return None
    episode = next_episode(plan, state)
    if episode is None:
        return None
    return {"candidate": episode, "lane": "series_cliffhanger",
            "approval_required": bool(approval_required),
            "quota_cost": 1, "publisher_eligible": False,
            "gates": ["creative_quality", "originality", "copyright",
                      "quota", "publication_approval"]}


def catalog(premises, *, enabled: bool | None = None) -> list[dict]:
    """Episode story dicts for the existing candidate pool, lane permitting.

    Mirrors ``free_story_engine.catalog()`` shape so creative/quality gates
    treat episodes like any other candidate.  Returns ``[]`` when the lane
    is off, so wiring this into a catalog list changes nothing by default.
    """
    if not lane_enabled(enabled):
        return []
    episodes: list[dict] = []
    for premise in premises or []:
        episodes.extend(plan_series(premise)["episodes"])
    return episodes


if __name__ == "__main__":  # pragma: no cover - manual preview only
    demo = plan_series({"title": "The Door That Remembered the Moon",
                        "protagonist": "Niko", "episodes": 6,
                        "object": "the silver bell"})
    print(json.dumps({k: demo[k] for k in
                      ("series_id", "title", "originality")}, indent=2))
    for ep in demo["episodes"]:
        print(ep["series_episode"], ep["title"],
              round(sum(b["duration"] for b in ep["story_beats"]), 1), "s")
