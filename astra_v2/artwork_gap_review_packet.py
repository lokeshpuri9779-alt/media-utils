"""Build a human-reviewable artwork packet from ASTRA's scene-gap report.

The packet is an intake aid only: it does not generate, approve, or publish art.
Every decision starts false and is bound to the exact story/scene identity.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from astra_v2.story_art_direction import illustration_requests

MAX_STORIES = 24
MAX_SCENES_PER_STORY = 24
TEXT_FIELDS = (
    "scene_environment", "story_environment", "scene_location", "setting",
    "visual_prompt", "visual_intent", "visual", "speech", "action",
    "story_action", "story_prop", "story_subject",
)


def _text(value, limit=600):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def _scene_illustration_request(context, content_id, shot, authored):
    """Prepare an exact-scene prompt only when the source beat is independently bound.

    This is a prompt handoff, not a provider call, generated asset, or approval.
    """
    if not isinstance(context, dict) or context.get("content_id") != content_id:
        return {"status": "not_prepared", "reason": "story_identity_unverified"}
    if not isinstance(authored, dict) or authored.get("source_beat_found") is not True:
        return {"status": "not_prepared", "reason": "source_beat_unverified"}
    beats = context.get("story_beats")
    index = shot - 1
    if not isinstance(beats, list) or not 0 <= index < len(beats):
        return {"status": "not_prepared", "reason": "source_scene_unavailable"}
    beat = beats[index]
    fields = authored.get("authored_fields")
    fields = fields if isinstance(fields, dict) else {}
    source_speech = beat.get("speech") if isinstance(beat, dict) else None
    authored_speech = fields.get("speech")
    normalize = lambda value: " ".join(value.split()) if isinstance(value, str) else ""
    if not normalize(source_speech) or normalize(source_speech) != normalize(authored_speech):
        return {"status": "not_prepared", "reason": "source_beat_text_mismatch"}
    source_visual_prompt = beat.get("visual_prompt") if isinstance(beat, dict) else None
    authored_visual_prompt = fields.get("visual_prompt")
    if authored_visual_prompt is not None:
        source_visual = normalize(source_visual_prompt)
        authored_visual = normalize(authored_visual_prompt)
        # The upstream repair-queue schema intentionally clips authored fields
        # to 160 characters. Accept that exact prefix only when the excerpt is
        # full-length; the illustration prompt is still built from the complete
        # source beat, never from the truncated review excerpt.
        truncated_source_excerpt = (
            len(authored_visual) == 160
            and bool(source_visual)
            and source_visual.startswith(authored_visual)
        )
        if source_visual != authored_visual and not truncated_source_excerpt:
            return {"status": "not_prepared", "reason": "source_visual_prompt_mismatch"}
    try:
        requests = illustration_requests(context)
    except (TypeError, ValueError) as exc:
        reason = str(exc).split(":", 1)[0][:96] or "art_direction_invalid"
        return {"status": "not_prepared", "reason": reason}
    if index >= len(requests):
        return {"status": "not_prepared", "reason": "source_scene_request_missing"}
    request = requests[index]
    return {
        "status": "prepared_not_submitted",
        "story_content_id": content_id,
        "review_scene_id": "",
        "source_scene_ordinal": request["scene_id"],
        "story_visual_sha256": request["story_visual_sha256"],
        "prompt": request["prompt"],
        "continuity_status": "not_verified",
        "provider_submitted": False,
        "asset_generated": False,
    }



def _art_direction_readiness(story_context, authored_fields):
    """Expose missing visual-bible inputs without inventing character designs."""
    story_context = story_context if isinstance(story_context, dict) else {}
    authored_fields = authored_fields if isinstance(authored_fields, dict) else {}
    bible = story_context.get("visual_bible")
    bible = bible if isinstance(bible, dict) else {}

    cast = story_context.get("story_cast")
    cast_names = []
    if isinstance(cast, list):
        for member in cast[:12]:
            name = member if isinstance(member, str) else (
                member.get("name") if isinstance(member, dict) else None
            )
            name = _text(name, 64)
            if name and name.casefold() not in {item.casefold() for item in cast_names}:
                cast_names.append(name)

    characters = bible.get("characters")
    if not isinstance(characters, dict):
        characters = {}
    character_names = {
        _text(name, 64).casefold() for name, description in characters.items()
        if isinstance(name, str) and isinstance(description, str) and description.strip()
    }
    missing_character_designs = [name for name in cast_names
                                 if name.casefold() not in character_names]
    style = _text(bible.get("style"), 300)
    scene_prompt = _text(authored_fields.get("visual_prompt"), 600)
    missing = []
    if not style:
        missing.append("human_authored_visual_style")
    if missing_character_designs:
        missing.append("human_authored_character_designs")
    if not scene_prompt:
        missing.append("source_bound_scene_visual_prompt")

    # Values here are source evidence only. Empty fields are deliberate prompts
    # for the reviewer, not generated suggestions or implied approvals.
    return {
        "status": "source_evidence_complete" if not missing else "human_input_required",
        "missing_inputs": missing,
        "source_evidence": {
            "story_cast_names": cast_names,
            "story_environment": _text(story_context.get("story_environment"), 160),
            "scene_visual_prompt": scene_prompt,
            "existing_visual_style": style,
            "existing_character_design_names": sorted(
                name for name in characters
                if isinstance(name, str) and name.strip()
                and isinstance(characters[name], str) and characters[name].strip()
            ),
        },
        "human_completion": {
            "visual_style_description": "" if not style else None,
            "character_designs": {name: "" for name in missing_character_designs},
        },
        "visual_direction_scope": "per_story",
        "global_style_lock": False,
        "scene_composition_may_vary": True,
        "proposal_status": "not_proposed",
        "human_confirmation_required": True,
        "automatic_generation": False,
        "automatic_approval": False,
        "publication_approval": False,
    }

def build_packet(report):
    """Convert a bounded gap report into explicit per-scene review tasks."""
    if (not isinstance(report, dict)
            or report.get("schema_version") != 2
            or report.get("report_type") != "fiction_scene_artwork_repair_queue"
            or report.get("publication_approval") is not False
            or report.get("semantic_quality") != "not_verified"
            or report.get("automatic_image_generation") is not False
            or report.get("automatic_scene_substitution") is not False):
        raise ValueError("untrusted_artwork_gap_report")
    items = report.get("items")
    if not isinstance(items, list) or len(items) > MAX_STORIES:
        raise ValueError("invalid_artwork_gap_items")

    tasks, seen = [], {}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("invalid_artwork_gap_item")
        content_id = _text(item.get("content_id"), 96)
        shots = item.get("missing_shots")
        if not content_id or not isinstance(shots, list) or len(shots) > MAX_SCENES_PER_STORY:
            raise ValueError("invalid_artwork_gap_story")
        context = item.get("story_context")
        context = context if isinstance(context, dict) else {}
        title = _text(context.get("title"), 160)
        for row in shots:
            if not isinstance(row, dict):
                raise ValueError("invalid_artwork_gap_scene")
            shot = row.get("shot")
            if type(shot) is not int or not 1 <= shot <= 256:
                raise ValueError("invalid_artwork_gap_shot")
            scene_id = _text(row.get("scene_id"), 96)
            key = (content_id, scene_id or f"missing-scene-id-shot-{shot}")
            signature = json.dumps(
                {"story_title": title, "scene": row},
                ensure_ascii=False, sort_keys=True, separators=(",", ":"),
            )
            if key in seen:
                if seen[key] == signature:
                    # The gap producer can emit the same diagnostic twice when
                    # independent checks report the identical missing scene.
                    # Collapse only byte-equivalent scene evidence; conflicting
                    # evidence for one story/scene identity remains a hard error.
                    continue
                raise ValueError("duplicate_artwork_review_identity")
            seen[key] = signature
            authored = row.get("authored_context")
            authored = authored if isinstance(authored, dict) else {}
            fields = authored.get("authored_fields")
            fields = fields if isinstance(fields, dict) else {}
            excerpts = {name: _text(fields.get(name)) for name in TEXT_FIELDS
                        if _text(fields.get(name))}
            brief = row.get("review_brief")
            brief = brief if isinstance(brief, dict) else {}
            illustration_request = _scene_illustration_request(
                context, content_id, shot, authored
            )
            illustration_request["review_scene_id"] = scene_id
            tasks.append({
                "content_id": content_id,
                "story_title": title,
                "scene_id": scene_id,
                "scene_identity_status": "bound" if scene_id else "missing_scene_id_not_archive_eligible",
                "scene_identity_source": (
                    _text(row.get("scene_id_source"), 48)
                    or ("gap_report" if scene_id else "unresolved")
                ),
                "shot": shot,
                "gap_reason": row.get("reason") if row.get("reason") in {
                    "scene_unresolved", "no_matching_background"} else "unknown",
                "renderer_issue": _text(row.get("renderer_issue"), 220),
                "authored_context_source": (
                    "unmodified_story_input" if authored.get("source_beat_found") is True
                    else "unavailable"
                ),
                "authored_fields": excerpts,
                "illustration_request": illustration_request,
                "art_direction_readiness": _art_direction_readiness(
                    context, fields
                ),
                "known_cast_names": [
                    _text(x, 64) for x in brief.get("known_cast_names", [])[:12]
                    if _text(x, 64)
                ] if isinstance(brief.get("known_cast_names"), list) else [],
                "character_design_reference": {
                    _text(k, 64): _text(v, 240)
                    for k, v in list(brief.get("character_design_reference", {}).items())[:12]
                    if isinstance(k, str) and _text(k, 64) and isinstance(v, str) and _text(v, 240)
                } if isinstance(brief.get("character_design_reference"), dict) else {},
                # Carry the scene-specific direction through to the actual
                # reviewer-facing packet; a richer internal brief is not enough.
                "scene_visual_prompt": _text(brief.get("scene_visual_prompt"), 600),
                "visual_style_reference": _text(brief.get("visual_style_reference"), 300),
                "continuity_reference": _text(brief.get("continuity_reference"), 400),
                "review_checklist": [
                    "Artwork depicts the exact narrated event, not merely its setting",
                    "Visible characters match the supplied cast and design references",
                    "Character poses, props, and interactions match the authored beat",
                    "Environment and background match the authored scene",
                    "Character and prop continuity match adjacent scenes",
                    "Artwork is original or has documented permission and license",
                ],
                "do_not_infer": brief.get("do_not_infer", [
                    "unwritten location or environment",
                    "unwritten character actions or prop interactions",
                ]),
                "asset_submission": {
                    "relative_path": "",
                    "sha256": "",
                    "provenance": "",
                    "license": "",
                },
                "independent_review": {
                    "reviewer": "",
                    "reviewed_at": "",
                    "semantic_match": False,
                    "character_continuity": False,
                    "approved": False,
                    "notes": "",
                },
                "archive_eligible": False,
                "publication_approval": False,
            })

    return {
        "schema_version": 1,
        "kind": "astra_independent_scene_artwork_review_packet",
        "source_report_lane": report.get("lane"),
        "task_count": len(tasks),
        "review_status": "pending_human_artwork_and_provenance_review",
        "visual_direction_policy": {
            "scope": "per_story",
            "global_style_lock": False,
            "story_style_must_be_human_authored_or_confirmed": True,
            "scene_composition_may_vary": True,
            "character_and_prop_continuity_scope": "within_story",
            "narrative_fidelity_required": True,
            "ai_visual_direction_is_proposal_only": True,
        },
        "semantic_quality": "not_verified",
        "automatic_image_generation": False,
        "automatic_approval": False,
        "publication_approval": False,
        "publication_triggered": False,
        "instructions": (
            "Attach artwork and provenance for each exact story/scene. A reviewer "
            "must inspect the image itself and complete every independent-review "
            "field. Missing scene IDs must be resolved from the source story before "
            "archiving. This packet cannot approve or publish artwork."
        ),
        "tasks": tasks,
    }


def write_packet(report_path, output_path):
    source, destination = Path(report_path), Path(output_path)
    packet = build_packet(json.loads(source.read_text(encoding="utf-8")))
    if source.resolve() == destination.resolve():
        raise ValueError("review_packet_must_not_overwrite_gap_report")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    try:
        temporary.write_text(json.dumps(packet, ensure_ascii=False, indent=2,
                                        sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return {"path": str(destination), "task_count": packet["task_count"],
            "publication_approval": False, "publication_triggered": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    print(json.dumps(write_packet(args.report, args.output), sort_keys=True))
