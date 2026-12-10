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

    def complete_beat(core, context, beat_name):
        """Add relevant context without ever cutting authored causal language."""
        speech = core.strip()
        for sentence in context:
            candidate = f"{speech} {sentence}".strip()
            if _word_count(candidate) <= 42:
                speech = candidate
            if 36 <= _word_count(speech) <= 42:
                return speech
        # Short engine phrases can leave a beat just below the minimum after
        # all tailored context has been considered. Add a concise audit sentence
        # rather than truncating any authored problem/intervention/revelation/outcome.
        for sentence in (
            "The team recorded each result.",
            "Neighbors could verify the evidence.",
            "The safeguard remained under review.",
        ):
            candidate = f"{speech} {sentence}".strip()
            if _word_count(candidate) <= 42:
                speech = candidate
            if 36 <= _word_count(speech) <= 42:
                return speech
        count = _word_count(speech)
        raise ValueError(
            f"Plot-engine {beat_name} beat cannot reach 36-42 words "
            f"without clipping causal content (has {count})"
        )

    speeches = (
        (
            "reveal",
            complete_beat(
                f"{actor.capitalize()} faced {problem[0].lower() + problem[1:]} at {setting}. {stakes.capitalize()}",
                (
                    "They logged observations.",
                    "Records stayed available.",
                    "Checks remained independent.",
                    f"{actor.capitalize()} recorded the first warning and checked nearby reports.",
                    "The team saved the original readings for an independent comparison.",
                    "They marked the location before anyone changed the equipment.",
                ),
                "reveal",
            ),
        ),
        (
            "build",
            complete_beat(
                f"{actor.capitalize()} {intervention}. {obstacle.capitalize()}",
                (
                    "They logged readings.",
                    "The team checked again.",
                    "Evidence stayed available.",
                    f"The team repeated the test and compared its readings with {discovery}.",
                    f"They used {method} and recorded each result before changing anything.",
                    "The team checked the readings against the original warning.",
                ),
                "build",
            ),
        ),
        (
            "twist",
            complete_beat(
                f"{revelation}. {actor.capitalize()} verified the timeline and original clue",
                (
                    "They compared records.",
                    "The clue remained unchanged.",
                    "Checks ruled out coincidence.",
                    f"The team compared the result with {discovery} and ruled out coincidence.",
                    f"They used {method} to check the evidence before changing the plan.",
                    "The original record confirmed what had changed.",
                ),
                "twist",
            ),
        ),
        (
            "payoff",
            complete_beat(
                f"{actor.capitalize()} {outcome}. A second test confirmed the repair",
                (
                    "They logged results.",
                    "Neighbors checked records.",
                    "The safeguard remained active.",
                    "They logged the result for later review.",
                    f"The team recorded {consequence} so neighbors could verify the result later.",
                    "They shared the evidence and kept the final measurements.",
                    "A follow-up check confirmed the safeguard remained in place.",
                ),
                "payoff",
            ),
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
