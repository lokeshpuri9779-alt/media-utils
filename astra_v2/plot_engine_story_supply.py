"""Coherent story-level plot-engine proposals for the unreviewed supply pool.

Each proposal follows one problem -> intervention -> revelation -> outcome
chain. These are drafts only; novelty and publication gates remain downstream.
"""
import hashlib
import re

from astra_v2.autonomous_story_proposals import (
    ACTORS,
    PLOT_ENGINES,
    SETTINGS,
    STAKES,
    DISCOVERIES,
    INVESTIGATION_METHODS,
    OBSTACLES,
    CONSEQUENCES,
    _pick,
    _visual_for_beat,
)


def _word_count(text):
    return len(re.findall(r"\b[\w’'-]+\b", str(text)))


def plot_engine_proposal(index):
    """Return a deterministic four-beat draft driven by one complete plot engine."""
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        raise ValueError("Invalid plot-engine proposal index")

    engine_index = (index // 4) % len(PLOT_ENGINES)
    problem, intervention, revelation, outcome = PLOT_ENGINES[engine_index]
    actor, role = _pick(index, ACTORS, 1)
    setting, setting_visual = _pick(index, SETTINGS, 7)
    stakes = _pick(index, STAKES, 13)
    discovery = _pick(index, DISCOVERIES, 17)
    method = _pick(index, INVESTIGATION_METHODS, 19)
    obstacle = _pick(index, OBSTACLES, 23)
    consequence = _pick(index, CONSEQUENCES, 29)

    speeches = (
        (
            "reveal",
            f"{actor.capitalize()} discovered that {problem[0].lower() + problem[1:]} at {setting}. "
            f"{stakes.capitalize()}. Rather than accuse anyone, {actor} recorded what changed, "
            "when it began, and who or what was affected before choosing an explanation.",
        ),
        (
            "build",
            f"{actor.capitalize()} {intervention}, using {method}. {obstacle.capitalize()}; "
            "the first result did not settle the question. The team repeated the observation, "
            f"compared it with {discovery}, and kept the original evidence untouched while checking each assumption.",
        ),
        (
            "twist",
            f"{revelation}. {actor.capitalize()} checked that explanation against the recorded timeline "
            "and the original clue. The result connected the opening problem to the investigation, "
            "ruled out the first assumption, and showed what had actually changed.",
        ),
        (
            "payoff",
            f"{actor.capitalize()} {outcome}. The team verified the result with a second test, "
            "explained the evidence to the people affected, and recorded a practical safeguard "
            f"{consequence}. The solution addressed the cause rather than hiding its symptoms.",
        ),
    )

    beats = []
    for beat_name, speech in speeches:
        count = _word_count(speech)
        if not 36 <= count <= 42:
            raise ValueError(f"Plot-engine {beat_name} beat has {count} words; expected 36-42")
        beats.append({
            "story_beat": beat_name,
            "speech": speech,
            "visual": _visual_for_beat(speech, setting_visual, setting_visual),
        })

    fingerprint_text = " ".join(beat["speech"] for beat in beats).casefold()
    fingerprint = hashlib.sha256(fingerprint_text.encode()).hexdigest()
    return {
        "content_id": "astra-plot-engine-" + hashlib.sha256(
            f"plot-engine-{index}".encode()
        ).hexdigest()[:20],
        "title": f"The {role.title()} and the {setting.split()[-1].title()} Crisis",
        "kind": "unreviewed_causal_draft",
        "production_ready": False,
        "proposal_index": index,
        "plot_engine_id": f"plot-engine-{engine_index:02d}",
        "premise_id": f"plot-engine-premise-{engine_index:02d}",
        "outcome_id": f"plot-engine-outcome-{engine_index:02d}",
        "plot_structure": "problem_intervention_revelation_outcome",
        "plot_fingerprint": fingerprint,
        "story_beats": beats,
    }
