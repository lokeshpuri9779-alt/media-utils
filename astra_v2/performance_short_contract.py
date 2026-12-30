"""Performance-first Shorts contract for ASTRA.

This is an isolated, review-only contract. It does not change the live four-beat
renderer or publishing path until compatibility is proven in a separate rollout.
"""
from __future__ import annotations

import hashlib
import math
import re

from astra_v2.story_action_motion import choose_action

SCENE_ROLES = (
    "hook", "stakes", "attempt", "setback", "discovery", "climax", "payoff",
    "reveal", "build", "twist", "mechanism", "reflection", "cta"
)
MIN_SCENES = 4
MAX_SCENES = 12
MIN_SECONDS = 0.0
MAX_SECONDS = 60.0
MIN_SCORE = 80
RENDERER_PROPS = (
    "box", "book", "ball", "flower", "lantern", "key", "bell",
    "compass", "shield", "rocket", "heart", "wrench", "clock",
)
_PROP_TERMS = {
    "box": ("box", "chest", "treasure chest", "package", "parcel", "gift", "present"),
    "book": ("book", "letter", "letters", "pages", "scroll"),
    "ball": ("ball", "orb", "marble"),
    "flower": ("flower", "bouquet", "rose"),
    "lantern": ("lantern", "lamp", "light"),
    "key": ("key", "keys"),
    "bell": ("bell", "chime"),
    "compass": ("compass", "navigation dial"),
    "shield": ("shield", "badge"),
    "rocket": ("rocket", "spaceship"),
    "heart": ("heart", "valentine"),
    "wrench": ("wrench", "spanner"),
    "clock": ("clock", "timepiece"),
}


def _renderer_prop_is_visible(prop: str, visual_prompt: str) -> bool:
    if prop == "none":
        return True
    terms = _PROP_TERMS.get(prop)
    return bool(terms and any(re.search(r"\b" + re.escape(term) + r"\b", visual_prompt, re.I)
                              for term in terms))


def _norm(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(value or "").casefold()))


def premise_fingerprint(premise: dict) -> str:
    """Fingerprint the causal mechanism, not character names or setting."""
    fields = ("central_conflict", "failed_attempt", "causal_discovery", "resolution")
    values = [_norm(premise.get(key, "")) for key in fields]
    if not all(values):
        raise ValueError("premise_missing_causal_fields")
    return hashlib.sha256("|".join(values).encode("utf-8")).hexdigest()


def validate_short_outline(outline: dict, history=()) -> dict:
    """Validate a flexible 4–12 scene short; never grants production approval."""
    if not isinstance(outline, dict):
        raise ValueError("outline_must_be_object")
    character_bible = outline.get("character_bible")
    if not isinstance(character_bible, str) or not 15 <= len(character_bible.strip()) <= 240:
        raise ValueError("character_bible_missing_or_invalid")
    premise = outline.get("premise")
    if not isinstance(premise, dict):
        raise ValueError("premise_missing")
    fingerprint = premise_fingerprint(premise)
    if fingerprint in set(history):
        raise ValueError("repeated_underlying_plot_mechanism")

    scenes = outline.get("scenes")
    if not isinstance(scenes, list) or not MIN_SCENES <= len(scenes) <= MAX_SCENES:
        raise ValueError(f"short_scene_count_must_be_{MIN_SCENES}_to_{MAX_SCENES}")

    visual_subjects = {str(scene.get("visual", "")).strip() for scene in scenes if isinstance(scene, dict)}
    if len(visual_subjects) != 1:
        raise ValueError("protagonist_species_must_remain_consistent")
    scene_durations = []
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise ValueError(f"scene_{index}_invalid")
        if scene.get("role") not in SCENE_ROLES:
            raise ValueError(f"scene_{index}_role_invalid")
        duration = scene.get("duration_seconds")
        if not isinstance(duration, (int, float)) or isinstance(duration, bool) or not 0.0 < duration <= 30.0:
            raise ValueError(f"scene_{index}_duration_invalid")
        scene_durations.append(float(duration))
        for field in ("narration", "action", "visual_prompt", "camera", "environment", "headline", "speech", "label"):
            minimum_length = 3 if field == "action" else 8
            if not isinstance(scene.get(field), str) or len(scene[field].strip()) < minimum_length:
                raise ValueError(f"scene_{index}_{field}_missing")
        if choose_action({"action": scene["action"]}) == "idle":
            raise ValueError(f"scene_{index}_action_not_animatable")
        for field in ("visual", "story_environment", "story_beat"):
            if not isinstance(scene.get(field), str) or not scene[field].strip():
                raise ValueError(f"scene_{index}_{field}_missing")
        story_prop = scene.get("story_prop")
        if story_prop is not None:
            if story_prop != "none" and story_prop not in RENDERER_PROPS:
                raise ValueError(f"scene_{index}_story_prop_unsupported")
            if not _renderer_prop_is_visible(story_prop, scene["visual_prompt"]):
                raise ValueError(f"scene_{index}_story_prop_not_visible")
        props = scene.get("required_props")
        if not isinstance(props, list) or any(not isinstance(p, str) or not p.strip() for p in props):
            raise ValueError(f"scene_{index}_required_props_invalid")
        visual = scene["visual_prompt"].casefold()
        if character_bible.strip().casefold() not in visual:
            raise ValueError(f"scene_{index}_character_bible_missing")
        for prop in props:
            if prop.casefold() not in visual:
                raise ValueError(f"scene_{index}_required_prop_not_in_visual_prompt:{prop}")
        if scene.get("transition_question") is not None and not isinstance(scene.get("transition_question"), str):
            raise ValueError(f"scene_{index}_transition_question_invalid")
    if scenes[0].get("role") not in ("hook", "reveal") or scenes[-1].get("role") not in ("payoff", "cta"):
        raise ValueError("short_opening_or_payoff_role_invalid")
    total = math.fsum(scene_durations)
    if not MIN_SECONDS < total <= MAX_SECONDS:
        raise ValueError("short_duration_out_of_range")

    scorecard = outline.get("scorecard")
    if not isinstance(scorecard, dict):
        raise ValueError("scorecard_missing")
    dimensions = ("originality", "hook", "emotional_payoff", "progression", "visual_clarity", "audience_fit")
    if any(not isinstance(scorecard.get(key), int) or not 0 <= scorecard[key] <= weight
           for key, weight in zip(dimensions, (25, 20, 15, 15, 15, 10))):
        raise ValueError("scorecard_invalid")
    score = sum(scorecard[key] for key in dimensions)
    hard_failures = outline.get("hard_failures", [])
    if not isinstance(hard_failures, list):
        raise ValueError("hard_failures_invalid")
    return {
        "valid": score >= MIN_SCORE and not hard_failures,
        "score": score,
        "minimum_score": MIN_SCORE,
        "duration_seconds": round(total, 2),
        "scene_count": len(scenes),
        "premise_fingerprint": fingerprint,
        "hard_failures": hard_failures,
        "approved": False,
        "production_ready": False,
        "published": False,
    }


def to_renderer_beats(outline: dict) -> list:
    """Translate an approved-shape outline into Studio's existing scene schema.

    This is a structural adapter only. It never grants editorial or publication
    approval; downstream gates remain mandatory.
    """
    result = validate_short_outline(outline)
    if not result["valid"]:
        raise ValueError("performance_short_not_valid")
    role_map = {
        "hook": "reveal", "reveal": "reveal", "stakes": "build", "build": "build",
        "attempt": "build", "setback": "mechanism", "mechanism": "mechanism",
        "discovery": "twist", "twist": "twist", "climax": "mechanism",
        "payoff": "payoff", "cta": "payoff", "reflection": "build",
    }
    beats = []
    from astra_v2.openai_creative import VISUALS, visual_subject_matches
    from astra_v2.visual_artifact_library import SCENES
    for scene in outline["scenes"]:
        if scene["visual"] not in VISUALS or not visual_subject_matches(scene["visual"], scene["visual_prompt"]):
            raise ValueError("performance_scene_visual_subject_mismatch")
        if scene["story_environment"] not in SCENES or not re.search(r"\b" + re.escape(scene["story_environment"]) + r"\b", scene["visual_prompt"], re.I):
            raise ValueError("performance_scene_environment_mismatch")
        beats.append({
            "headline": scene["headline"],
            "source_scene_id": str(scene.get("scene_id") or scene.get("id") or f"scene_{len(beats) + 1:02d}"),
            "speech": scene["speech"],
            "visual": scene["visual"],
            "label": scene["label"],
            "sub": "AN ORIGINAL RAYVAN STORY",
            "story_beat": role_map[scene["role"]],
            "visual_prompt": scene["visual_prompt"],
            "story_environment": scene["story_environment"],
            "duration": float(scene["duration_seconds"]),
            "story_action": scene["action"],
            "camera": scene["camera"],
            "environment": scene["environment"],
            "required_props": list(scene["required_props"]),
            "story_prop": scene.get("story_prop"),
            "transition_question": scene.get("transition_question", ""),
            "performance_role": scene["role"],
            "performance_short": True,
        })
    return beats


def validate_rendered_duration(duration_seconds: float) -> None:
    """Allow any positive Short duration up to and including 60 seconds."""
    try:
        duration = float(duration_seconds)
    except (TypeError, ValueError):
        raise ValueError("rendered_duration_invalid")
    if not MIN_SECONDS < duration <= MAX_SECONDS:
        raise ValueError("rendered_duration_out_of_range")


def renderer_outline_from_story(story: dict) -> dict:
    """Normalize the generator's persisted candidate fields for Studio."""
    if not isinstance(story, dict):
        raise ValueError("performance_story_must_be_object")
    return {
        "premise": story.get("performance_premise") or story.get("premise"),
        "character_bible": story.get("character_bible"),
        "scenes": story.get("performance_scenes"),
        "scorecard": story.get("performance_scorecard"),
        "hard_failures": story.get("performance_hard_failures", []),
    }
