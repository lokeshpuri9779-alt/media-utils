"""Machine-only pre-render eligibility for ASTRA story candidates.

Autonomous publishing removes human sign-off as a prerequisite while retaining
production readiness, editorial-quality, novelty, scene-capability and publication
checks. Human-authored/reviewed provenance remains required in legacy mode.
"""
import os

from astra_v2.story_editorial import editorial_issues
from astra_v2.publication_quality import publication_rejection
from astra_v2.directed_scene_contract import directed_scene_issue, validate_directed_scene
from astra_errors import CreativeReject

REVIEWED_KINDS = frozenset({"authored_causal_story"})


def candidate_issues(story, history=()):
    issues = []
    if not isinstance(story, dict):
        return ["invalid_story"]
    autonomous = os.getenv("ASTRA_AUTONOMOUS_PUBLISHING", "0") == "1"
    if not autonomous and story.get("kind") not in REVIEWED_KINDS:
        issues.append("not_reviewed_authored_story")
    if story.get("production_ready") is not True:
        issues.append("not_production_ready")
    rejection = publication_rejection(story)
    # Reuse the renderer's known scene-capability contract before expensive
    # narration/render work. A matching, verified complete scene-art asset may
    # satisfy a limitation; a generic icon or a prop alone may not.
    beats = story.get("story_beats")
    if isinstance(beats, list):
        for index, beat in enumerate(beats, 1):
            if not isinstance(beat, dict):
                issues.append("invalid_story_beat_%d" % index)
                continue
            scene = dict(beat)
            scene.setdefault("story_title", story.get("title", ""))
            scene.setdefault("story_content_id", story.get("content_id", ""))
            scene.setdefault("story_subject", story.get("subject", ""))
            scene.setdefault("story_cast", story.get("cast", []))
            issue = directed_scene_issue(scene)
            if not issue:
                continue
            try:
                validate_directed_scene(scene)
            except CreativeReject:
                issues.append("scene_%d_%s" % (index, issue))
    if rejection:
        issues.append("publication_" + rejection)
    issues.extend(editorial_issues(story, history))
    if not story.get("plot_fingerprint"):
        issues.append("missing_plot_fingerprint")
    return sorted(set(issues))


def approved_authored_candidates(stories, history=()):
    """Filter candidates using machine gates; autonomous mode removes human sign-off only."""
    result = []
    seen = list(history)
    for story in stories:
        if not candidate_issues(story, seen):
            result.append(story)
            seen.append(story)
    return result
