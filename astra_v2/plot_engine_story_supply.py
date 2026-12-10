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
            f"{actor.capitalize()} faced {problem[0].lower() + problem[1:]} at {setting}. "
            f"{stakes.capitalize()}. {actor.capitalize()} logged the time and place, then checked which system or people were affected.",
        ),
        (
            "build",
            f"{actor.capitalize()} {intervention}. {obstacle.capitalize()}. The team repeated the test "
            f"and compared it with {discovery}, then checked each step against evidence.",
        ),
        (
            "twist",
            f"{revelation}. {actor.capitalize()} checked it against the timeline and original clue. "
            "That linked the opening problem to the investigation, ruled out the first assumption, "
            "and identified what had changed.",
        ),
        (
            "payoff",
            f"{actor.capitalize()} {outcome}. A second test confirmed the result. The team shared "
            f"the evidence and recorded a safeguard {consequence}, so neighbors could verify the repair later.",
        ),
    )

    beats = []
    for beat_name, speech in speeches:
        words = speech.split()
        if len(words) > 42:
            speech = " ".join(words[:42]).rstrip(" ,;:") + "."
        elif len(words) < 36:
            speech = speech.rstrip(" .") + " before acting."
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
