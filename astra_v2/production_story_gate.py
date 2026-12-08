"""Pre-render approval for new authored ASTRA story candidates.

A candidate must be explicitly authored/reviewed and still pass all
existing downstream audiovisual and publication checks.
"""
from astra_v2.story_editorial import editorial_issues
from astra_v2.publication_quality import publication_rejection
from astra_v2.directed_scene_contract import directed_scene_issue, validate_directed_scene
from astra_errors import CreativeReject

REVIEWED_KINDS = frozenset({"authored_causal_story"})


def candidate_issues(story, history=()):
    issues = []
    if not isinstance(story, dict):
        return ["invalid_story"]
    if story.get("kind") not in REVIEWED_KINDS:
        issues.append("not_reviewed_authored_story")
    if story.get("production_ready") is not True:
        issues.append("not_production_ready")
    rejection = publication_rejection(story)
    # Add a targeted pre-render guard for mechanical rocket repairs that the
    # current generic rocket icon cannot depict. Other renderer limitations
    # remain owned by publication_rejection to avoid duplicate or broader
    # rejections in the authored inventory.
    if not rejection:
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
                if directed_scene_issue(scene) != "unsupported_mechanical_rig_action_requires_scene_art":
                    continue
                try:
                    validate_directed_scene(scene)
                except CreativeReject as exc:
                    detail = str(exc).split(":")[-1].strip().replace(" ", "_")
                    issues.append("scene_%d_%s" % (index, detail))
    if rejection:
        issues.append("publication_" + rejection)
    issues.extend(editorial_issues(story, history))
    if not story.get("plot_fingerprint"):
        issues.append("missing_plot_fingerprint")
    return sorted(set(issues))


def approved_authored_candidates(stories, history=()):
    """Filter new authored candidates; never auto-promote proposal drafts."""
    result = []
    seen = list(history)
    for story in stories:
        if not candidate_issues(story, seen):
            result.append(story)
            seen.append(story)
    return result
