"""StoryWriter-inspired causal planning checks for original Shorts.

This is a local planning/validation layer, not an external model, and never
approves or publishes drafts. Existing quality and novelty gates remain active.
"""
ROLES = ("reveal", "build", "twist", "payoff")


def planning_issues(story):
    performance_scenes = story.get("performance_scenes")
    if performance_scenes is not None:
        if not isinstance(performance_scenes, list) or not 4 <= len(performance_scenes) <= 12:
            return ["performance_scene_count_must_be_4_to_12"]
        valid_roles = {"hook", "stakes", "attempt", "setback", "discovery", "climax", "payoff", "reveal", "build", "twist", "mechanism", "reflection", "cta"}
        issues = []
        speeches = []
        for index, scene in enumerate(performance_scenes, start=1):
            if not isinstance(scene, dict):
                return ["invalid_performance_scene"]
            if scene.get("role") not in valid_roles:
                issues.append("invalid_performance_scene_role")
            speech = str(scene.get("speech") or "").strip()
            speeches.append(speech.casefold())
            if len(speech.split()) < 5:
                issues.append("short_or_empty_performance_scene_narration")
            if not str(scene.get("visual") or "").strip():
                issues.append("missing_performance_scene_visual")
            if not str(scene.get("visual_prompt") or "").strip():
                issues.append("missing_performance_scene_visual_prompt")
        if len(set(speeches)) != len(speeches):
            issues.append("repeated_performance_scene_narration")
        if performance_scenes[0].get("role") not in ("hook", "reveal"):
            issues.append("missing_opening_hook")
        if performance_scenes[-1].get("role") not in ("payoff", "cta"):
            issues.append("missing_final_payoff")
        renderer_beats = story.get("story_beats") or []
        if not isinstance(renderer_beats, list) or len(renderer_beats) != len(performance_scenes):
            issues.append("renderer_beat_count_mismatch")
        return sorted(set(issues))

    beats = story.get("story_beats") or []
    if not isinstance(beats, list) or not 2 <= len(beats) <= 24:
        return ["story_requires_2_to_24_beats"]
    issues = []
    roles = []
    narrations = []
    for beat in beats:
        if not isinstance(beat, dict):
            return ["invalid_beat"]
        role = str(beat.get("story_beat") or "").strip()
        roles.append(role)
        speech = str(beat.get("speech") or "").strip()
        narrations.append(speech.casefold())
        if not speech:
            issues.append("empty_narration")
        if not str(beat.get("visual") or "").strip():
            issues.append("missing_visual_direction")
    if (roles[0] != "reveal" or roles[-1] != "payoff"
            or any(role not in ("build", "mechanism", "twist", "reveal", "payoff")
                   for role in roles[1:-1])):
        issues.append("missing_causal_story_progression")
    if len(set(narrations)) != len(narrations):
        issues.append("repeated_narration")
    return sorted(set(issues))


def is_planned_story(story):
    return not planning_issues(story)
