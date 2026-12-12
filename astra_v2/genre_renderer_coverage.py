"""Read-only diagnostics for visual-label overlap with the renderer prop registry.

Visual labels that are not prop-registry keys are not automatically errors:
they may describe actors, settings, or other visual concepts. This report is
not semantic review, renderer approval, or publication eligibility.
"""
from __future__ import annotations


def genre_renderer_coverage(stories):
    """Return bounded aggregate label overlap by genre without mutating stories."""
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
            "stories": 0, "beats": 0, "faithful_prop_labels": 0,
            "generic_prop_labels": 0, "non_prop_visual_labels": 0,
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
                row["faithful_prop_labels"] += 1
            elif label in generic:
                row["generic_prop_labels"] += 1
            else:
                # Not a prop key; do not misclassify as unsupported.
                row["non_prop_visual_labels"] += 1

    for row in rows.values():
        total = row["beats"]
        row["faithful_prop_label_rate"] = round(
            row["faithful_prop_labels"] / total, 4
        ) if total else 0.0
        row["prop_registry_overlap_rate"] = round(
            (row["faithful_prop_labels"] + row["generic_prop_labels"]) / total, 4
        ) if total else 0.0
    return {
        "status": "diagnostic_only",
        "semantic_quality": "not_verified",
        "publication_approval": False,
        "candidate_mutation": False,
        "genres": rows,
    }
