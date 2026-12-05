"""Read-only visual capability coverage diagnostics for unreviewed story proposals.

This report measures whether authored visual labels map to dedicated renderer
illustrations. It is not semantic review, renderer approval, or publication
eligibility. It never mutates candidates or changes any gate.
"""
from __future__ import annotations


def genre_renderer_coverage(stories):
    """Return bounded aggregate coverage by genre for proposal story beats."""
    from astra_v2.renderer_capabilities import renderer_prop_capabilities

    props = renderer_prop_capabilities()
    faithful = props["story_faithful"]
    generic = props["generic_fallback"]
    rows = {}
    for story in stories:
        if not isinstance(story, dict):
            continue
        genre = str(story.get("genre") or "unknown")[:48]
        row = rows.setdefault(genre, {
            "stories": 0, "beats": 0, "faithful_labels": 0,
            "generic_fallback_labels": 0, "unsupported_labels": 0,
            "unreviewed_stories": 0,
        })
        row["stories"] += 1
        if not story.get("production_ready") and story.get("kind") == "unreviewed_causal_draft":
            row["unreviewed_stories"] += 1
        beats = story.get("story_beats")
        if not isinstance(beats, (list, tuple)):
            continue
        for beat in beats[:24]:
            if not isinstance(beat, dict):
                continue
            label = str(beat.get("visual") or "").strip().casefold()
            if not label:
                continue
            row["beats"] += 1
            if label in faithful:
                row["faithful_labels"] += 1
            elif label in generic:
                row["generic_fallback_labels"] += 1
            else:
                row["unsupported_labels"] += 1

    for row in rows.values():
        total = row["beats"]
        row["faithful_rate"] = round(row["faithful_labels"] / total, 4) if total else 0.0
        row["measured_rate"] = round(
            (row["faithful_labels"] + row["generic_fallback_labels"]) / total, 4
        ) if total else 0.0
    return {
        "status": "diagnostic_only",
        "semantic_quality": "not_verified",
        "publication_approval": False,
        "candidate_mutation": False,
        "genres": rows,
    }
