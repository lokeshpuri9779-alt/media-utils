"""Review-only repair queue for fiction scenes missing verified backgrounds.

No image generation, source mutation, publication approval, or YouTube activity.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

FIELDS = ("story_environment", "scene_environment", "scene_location", "setting",
          "visual_prompt", "visual_intent", "visual", "speech", "action",
          "story_action", "story_prop", "story_subject", "story_level_environment")


def _text(value, limit=160):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def _source_beat_scene_id(content_id, shot, source, authored_context, authored_fields):
    """Bind an ordinal only when the original story beat proves the mapping.

    story_art_direction.illustration_requests assigns zero-padded scene IDs
    from the original story_beats order. Require matching story identity and
    exact, whitespace-normalized narration before using that same contract.
    """
    story = source.get("story_context") if isinstance(source, dict) else None
    if (not isinstance(story, dict)
            or story.get("content_id") != content_id
            or not isinstance(authored_context, dict)
            or authored_context.get("source_beat_found") is not True):
        return ""
    beats = story.get("story_beats")
    index = shot - 1
    if not isinstance(beats, list) or len(beats) > 24 or index >= len(beats):
        return ""
    beat = beats[index]
    source_speech = beat.get("speech") if isinstance(beat, dict) else None
    authored_speech = authored_fields.get("speech") if isinstance(authored_fields, dict) else None
    if not isinstance(source_speech, str) or not isinstance(authored_speech, str):
        return ""
    normalize = lambda value: " ".join(value.split())
    if not normalize(source_speech) or normalize(source_speech) != normalize(authored_speech):
        return ""
    # This is the same one-based, zero-padded identity used by
    # story_art_direction.illustration_requests for the exact source beat.
    return f"{shot:03d}"


def _review_brief(fields, story_context):
    """Build a factual illustrator handoff without inventing unresolved scene facts."""
    fields = fields if isinstance(fields, dict) else {}
    story_context = story_context if isinstance(story_context, dict) else {}
    beat_text = _text(fields.get("speech") or fields.get("visual_intent")
                      or fields.get("visual_prompt"), 600)
    cast = story_context.get("story_cast")
    cast_names, seen_cast = [], set()
    if isinstance(cast, list):
        for member in cast[:12]:
            name = member if isinstance(member, str) else (
                member.get("name") if isinstance(member, dict) else None
            )
            normalized = _text(name, 64)
            if normalized and normalized.casefold() not in seen_cast:
                cast_names.append(normalized)
                seen_cast.add(normalized.casefold())
    bible = story_context.get("visual_bible")
    character_designs = {}
    if isinstance(bible, dict):
        # Current anthology bibles nest designs under "characters". Retain
        # compatibility with older flat name -> description bibles, but never
        # mislabel style/continuity strings as character designs.
        designs = bible.get("characters")
        if not isinstance(designs, dict):
            designs = {
                name: value for name, value in bible.items()
                if name not in {"style", "continuity", "locations", "objects"}
            }
        for name, design in list(designs.items())[:12] if isinstance(designs, dict) else []:
            if isinstance(name, str) and isinstance(design, str) and design.strip():
                character_designs[_text(name, 64)] = _text(design, 240)
    visual_style = _text(bible.get("style"), 300) if isinstance(bible, dict) else ""
    continuity = _text(bible.get("continuity"), 400) if isinstance(bible, dict) else ""
    scene_visual_prompt = _text(fields.get("visual_prompt"), 600)
    beat_environment = _text(fields.get("scene_environment")
                                 or fields.get("story_environment")
                                 or fields.get("setting"))
    story_level_environment = _text(story_context.get("story_environment"))
    known = {
        # A story-level environment is explicit authored context, but it is
        # only a default for review; it does not assert every shot's exact set.
        "scene_environment": bool(beat_environment or story_level_environment),
        "scene_environment_source": (
            "beat_authored" if beat_environment else
            "story_level_default" if story_level_environment else "missing"
        ),
        "story_level_environment": story_level_environment,
        "scene_location": bool(_text(fields.get("scene_location"))),
        "visible_action": bool(_text(fields.get("action") or fields.get("story_action")
                                      or fields.get("visual_prompt") or fields.get("visual_intent"))),
        "foreground_prop": bool(_text(fields.get("story_prop"))),
        "subject": bool(_text(fields.get("story_subject"))),
    }
    return {
        "source_beat": beat_text,
        "scene_visual_prompt": scene_visual_prompt,
        "visual_style_reference": visual_style,
        "continuity_reference": continuity,
        "known_cast_names": cast_names,
        "character_design_reference": character_designs,
        "authored_visual_fields_present": known,
        "reviewer_must_confirm": [
            "specific_scene_and_camera_composition",
            "which_characters_are_visible",
            "the_narrated_action_is_visibly_depicted",
            "foreground_props_and_their_actor_relationship",
            "environment_and_background",
            "character_and_prop_continuity_with_adjacent_beats",
        ],
        "do_not_infer": [
            "unwritten_location_or_environment",
            "character_pose_or_action_not_shown_in_source_art",
            "prop_interaction_or_causal_event_from_a_generic_icon",
        ],
        "review_status": "human_art_direction_required",
        "publication_approval": False,
    }


def build_repair_queue(selection, *, lane):
    """Build bounded, explicitly unapproved evidence from rejected candidates."""
    if not isinstance(selection, dict) or not selection.get("background_review_gaps"):
        return None
    if type(lane) is not int or not 0 <= lane < 16:
        raise ValueError("invalid preload lane")
    gaps = []
    for source in selection["background_review_gaps"][:24]:
        if not isinstance(source, dict):
            continue
        cid = _text(source.get("content_id"), 96)
        rows = []
        raw = source.get("missing_shots")
        for row in (raw[:24] if isinstance(raw, list) else []):
            if not isinstance(row, dict):
                continue
            shot, reason = row.get("shot"), row.get("reason")
            if (type(shot) is not int or not 1 <= shot <= 256 or
                    reason not in ("scene_unresolved", "no_matching_background")):
                continue
            context = row.get("authored_context")
            context = context if isinstance(context, dict) else {}
            fields = context.get("authored_fields")
            fields = fields if isinstance(fields, dict) else {}
            excerpts = {k: _text(fields[k]) for k in FIELDS if _text(fields.get(k))}
            evidence = {
                "shot": shot, "reason": reason,
                "authored_context": {
                    "source": "unmodified_story_input" if context.get("source_beat_found") is True else "unavailable",
                    "source_beat_found": context.get("source_beat_found") is True,
                    "authored_fields": excerpts, "review_only": True,
                },
            }
            explicit_scene_id = _text(row.get("scene_id"), 96)
            scene_id = explicit_scene_id or _source_beat_scene_id(
                cid, shot, source, context, fields
            )
            if scene_id:
                evidence["scene_id"] = scene_id
                evidence["scene_id_source"] = (
                    "gap_report" if explicit_scene_id else "verified_story_beat_ordinal"
                )
            if _text(row.get("renderer_issue"), 220):
                evidence["renderer_issue"] = _text(row["renderer_issue"], 220)
            if reason == "no_matching_background" and _text(row.get("scene"), 48):
                evidence["scene"] = _text(row["scene"], 48)
            rows.append(evidence)
        if cid and rows:
            item = {
                "content_id": cid,
                "shot_count": source.get("shot_count") if type(source.get("shot_count")) is int else None,
                "missing_shot_count": len(rows), "missing_shots": rows,
                "publication_approval": False, "semantic_quality": "not_verified",
                "repair_status": "manual_scene_and_art_review_required",
            }
            # Preserve bounded source context and add a per-shot reviewer brief.
            # Missing visual facts stay explicit gaps; nothing is fabricated.
            context = source.get("story_context")
            safe_context = {}
            if isinstance(context, dict):
                try:
                    encoded = json.dumps(context, ensure_ascii=False, sort_keys=True)
                    if len(encoded) <= 16000:
                        safe_context = json.loads(encoded)
                        item["story_context"] = safe_context
                except (TypeError, ValueError):
                    pass
            beats = safe_context.get("story_beats")
            for evidence in rows:
                shot_index = evidence["shot"] - 1
                beat = beats[shot_index] if isinstance(beats, list) and shot_index < len(beats) else {}
                fields = evidence.get("authored_context", {}).get("authored_fields", {})
                merged = dict(beat) if isinstance(beat, dict) else {}
                merged.update(fields)
                evidence["review_brief"] = _review_brief(merged, safe_context)
            gaps.append(item)
    if not gaps:
        return None
    gaps.sort(key=lambda gap: (-gap["missing_shot_count"], gap["content_id"]))
    return {
        "schema_version": 2, "lane": lane,
        "report_type": "fiction_scene_artwork_repair_queue",
        "story_count": len(gaps),
        "missing_shot_count": sum(g["missing_shot_count"] for g in gaps),
        "scene_unresolved_count": sum(s["reason"] == "scene_unresolved"
                                      for g in gaps for s in g["missing_shots"]),
        "no_matching_background_count": sum(s["reason"] == "no_matching_background"
                                              for g in gaps for s in g["missing_shots"]),
        "renderer_issue_count": sum(bool(s.get("renderer_issue"))
                                    for g in gaps for s in g["missing_shots"]),
        "publication_approval": False, "semantic_quality": "not_verified",
        "automatic_scene_substitution": False, "automatic_image_generation": False,
        "items": gaps,
    }


def save_repair_queue(selection, *, lane, directory="runtime-health/artwork-gap-reports"):
    """Atomically create a lane-specific report only if real gaps were observed."""
    report = build_repair_queue(selection, lane=lane)
    if report is None:
        return None
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    output, temporary = root / f"lane-{lane}.json", root / f".lane-{lane}.json.tmp"
    try:
        temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return {"path": str(output), "story_count": report["story_count"],
            "missing_shot_count": report["missing_shot_count"],
            "publication_approval": False}
