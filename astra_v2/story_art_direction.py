"""Whole-story illustration requests. Prompts are direction, not visual approval."""
import hashlib
import json


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def scene_continuity_anchors(visual_bible, visual_prompt):
    """Select scene actors/props and retain the story's location/style anchors."""
    import re
    anchors = {}
    for category in ("characters", "objects"):
        entries = visual_bible.get(category, {})
        if not isinstance(entries, dict):
            continue
        selected = {
            name: description for name, description in entries.items()
            if isinstance(name, str) and name.strip()
            and (
                all(
                    re.search(r"(?<!\w)" + re.escape(token) + r"(?!\w)",
                              visual_prompt, flags=re.IGNORECASE)
                    for token in re.findall(r"[A-Za-z0-9]+", name)
                )
                or bool(re.search(
                    r"(?<!\w)" + re.escape(
                        re.findall(r"[A-Za-z0-9]+", name)[-1]
                    ) + r"(?!\w)",
                    visual_prompt, flags=re.IGNORECASE
                ))
            )
        }
        if selected:
            anchors[category] = selected
    locations = visual_bible.get("locations")
    if isinstance(locations, dict) and locations:
        anchors["locations"] = locations
    style = visual_bible.get("style")
    if style:
        anchors["style"] = style
    return anchors

def illustration_requests(story):
    """Keep narrative and supplied appearance bible identical across all shots.

    A missing bible is reported, never replaced with invented character details.
    Requests remain review-only until actual images pass continuity review.
    """
    identity = story.get("content_id")
    beats = story.get("story_beats")
    if not isinstance(identity, str) or not identity.strip():
        raise ValueError("Story identity required")
    if not isinstance(beats, list) or not beats:
        raise ValueError("Story beats required")
    if any(not isinstance(beat, dict) or not str(beat.get("speech", "")).strip()
           for beat in beats):
        raise ValueError("Every scene requires narrative action")
    bible = story.get("visual_bible")
    if not isinstance(bible, dict) or not bible:
        raise ValueError("art_direction_missing_visual_bible")
    # A narration sentence is not sufficient visual direction. Require an
    # authored, scene-specific action and a supplied continuity reference.
    if not any(isinstance(value, (str, list, dict)) and value
               for value in bible.values()):
        raise ValueError("art_direction_empty_visual_bible")
    for index, beat in enumerate(beats, start=1):
        visual_prompt = beat.get("visual_prompt")
        if not isinstance(visual_prompt, str) or not visual_prompt.strip():
            raise ValueError(f"art_direction_missing_scene_visual_prompt:{index:03d}")
    context = {"content_id": identity, "title": story.get("title", ""),
               "visual_bible": bible,
               "story_cast": story.get("story_cast", []),
               "story_environment": story.get("story_environment", ""),
               "beats": beats}
    version = hashlib.sha256(canonical(context).encode()).hexdigest()
    # Character conditioning seam: explicit character identity (or opt-in)
    # yields one deterministic seed shared by every scene. Prompt text is
    # unchanged; ordinary stories get no seed and behave exactly as before.
    from astra_v2.character_consistency import (
        character_identity_sha256, derive_character_seed, identity_from_story)
    identity_attributes = identity_from_story(story)
    character_seed = (derive_character_seed(identity_attributes)
                      if identity_attributes else None)
    requests = []
    for index, beat in enumerate(beats):
        scene_id = f"{index + 1:03d}"
        # Cloudflare FLUX accepts at most 2048 prompt characters. The previous
        # full-story-first layout silently dropped the selected scene, causing
        # different shots to depict the same action. Put scene action first.
        prompt = (
            "Create one original story illustration designed for a 9:16 vertical video. "
            "Compose the action vertically and keep every important face, character, "
            "prop and action inside the central 56 percent of the square image so a "
            "portrait framing can retain them. Show ONLY the selected scene action and "
            "characters, not other story events. No text, logos, labels, signatures, "
            "watermarks, artist marks, speech bubbles or panels. Render in the exact "
            "medium and visual style specified by the style bible; do not switch styles. "
            "Keep the same face, age, hair, clothing, proportions and props for each "
            "recurring character. Never duplicate a named character or add a title card. "
            + "Context ID: " + version[:16]
            + ". Scene " + scene_id + ": "
            + canonical({"action": beat.get("visual_prompt") or beat["speech"],
                         "narration": beat["speech"]})
            + " Scene continuity anchors (use these exact designs): "
            + canonical(scene_continuity_anchors(
                bible, beat.get("visual_prompt") or beat["speech"]))
        )
        if len(prompt) > 2048:
            raise ValueError("Scene illustration prompt exceeds 2048 characters; "
                             "shorten visual direction or bible before generation")
        request = {"story_content_id": identity, "scene_id": scene_id,
                   "story_visual_sha256": version, "prompt": prompt,
                   "visual_bible_supplied": bool(bible),
                   "continuity_status": "not_verified"}
        if character_seed is not None:
            request["character_seed"] = character_seed
            request["character_identity_sha256"] = character_identity_sha256(
                identity_attributes)
        requests.append(request)
    return requests


def bind_reviewed_scenes(plan, content_id, manifest_path):
    """Bind every directed beat to its independently approved exact-scene art.

    Return a new plan; never accept partial coverage or a scene from another story.
    """
    from astra.asset_library import load_assets
    if not isinstance(content_id, str) or not content_id.strip() or not plan:
        raise ValueError("Story identity and nonempty directed plan required")
    assets = load_assets(manifest_path)
    bound = []
    for index, shot in enumerate(plan):
        scene_id = f"{index + 1:03d}"
        matches = [asset for asset in assets
                   if asset.get("story_content_id") == content_id
                   and asset.get("scene_id") == scene_id
                   and asset.get("category") == "background"
                   and asset.get("sha256")]
        if len(matches) != 1:
            raise ValueError(f"Missing or ambiguous approved illustration for scene {scene_id}")
        bound.append({**shot, "artwork_asset_id": matches[0]["id"],
                      "story_content_id": content_id, "scene_id": scene_id,
                      "artwork_manifest_path": str(manifest_path)})
    return bound
