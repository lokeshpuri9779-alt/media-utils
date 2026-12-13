"""Free-tier Gemini provider for ASTRA OmniRoute. No billing enablement or paid fallback."""
import json
import os
import re
import time
import urllib.error
import urllib.request

from astra_v2.openai_creative import VISUALS, ROLES
from astra_v2.visual_artifact_library import SCENES
from astra_v2.renderer_aware_writing import background_scene_authoring_guidance, SUPPORTED_ANIMALS



def _ensure_environment_token(beat):
    """Repair a missing machine-readable scene tag without overriding conflicts."""
    if not isinstance(beat, dict):
        raise ValueError("Invalid Gemini beat")
    environment = beat.get("story_environment")
    prompt = beat.get("visual_prompt")
    if environment not in SCENES or not isinstance(prompt, str) or len(prompt.strip()) < 20:
        raise ValueError("Gemini requires a supported scene and concrete visual prompt")
    if re.search(r"\b" + re.escape(environment) + r"\b", prompt, re.I):
        return
    conflicting = [
        scene for scene in SCENES
        if scene != environment and re.search(r"\b" + re.escape(scene) + r"\b", prompt, re.I)
    ]
    if conflicting:
        raise ValueError("Gemini visual_prompt conflicts with story_environment: "
                         + environment + " vs " + ",".join(conflicting))
    beat["visual_prompt"] = prompt.rstrip(" .") + ". Environment tag: " + environment + "."


def enabled():
    return os.getenv("ASTRA_GEMINI_ENABLED") == "1" and bool(os.getenv("GEMINI_API_KEY"))



def recent_story_exclusions(prior_stories, limit=18):
    """Bounded newest-first story comparisons; not publication approval.

    The history loader appends multiple journals, including older protected
    history, so relying on list order or alphabetic titles hides current
    repeats. Sort only dated entries, then include undated *in-batch* stories
    when present. Never use this list as the actual duplicate safety ledger.
    """
    if type(limit) is not int or not 1 <= limit <= 32:
        raise ValueError("Invalid recent exclusion limit")
    dated, undated = [], []
    for position, item in enumerate(prior_stories):
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        clean_title = " ".join(title.split())[:105]
        record = {"title": clean_title}
        for name in ("central_conflict", "decisive_choice", "resolution"):
            raw = item.get(name)
            if isinstance(raw, str) and raw.strip():
                record[name] = " ".join(raw.split())[:135]
        stamp = next((
            item.get(name) for name in ("confirmed_at", "uploaded_at", "at")
            if isinstance(item.get(name), str) and item[name][:4].isdigit()
        ), "")
        if stamp:
            dated.append((stamp, position, record))
        elif item.get("kind") in ("microfiction", "authored_causal_story") and item.get("production_ready") is True:
            # Fresh unreviewed generator outputs lack publication timestamps.
            # These appear at the end of the batch history, not in the ledger.
            undated.append((position, record))
    dated.sort(key=lambda row: (row[0], row[1]), reverse=True)
    # New batch candidates first, then newest accepted or pending history.
    ordered = [item for _, item in reversed(undated[-8:])] + [
        item for _, _, item in dated
    ]
    result, seen = [], set()
    for item in ordered:
        key = item["title"].casefold()
        if key not in seen:
            result.append(item)
            seen.add(key)
        if len(result) == limit:
            break
    return result

def generate(excluded_ids, excluded_titles, prior_stories=(), premise=None):
    if not enabled():
        return None
    model = os.getenv("ASTRA_GEMINI_MODEL", "gemini-3.8-flash")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", model):
        raise ValueError("Invalid Gemini model")
    # Rotate concrete creative constraints so consecutive requests do not collapse onto one motif.
    domains = (
        "forest friendship mystery with fox and owl protagonists",
        "coastal harbor mystery with otter and fox protagonists",
        "city puzzle with squirrel and mouse protagonists",
        "village friendship dilemma with rabbit and fox protagonists",
        "forest survival adventure involving otter cooperation",
        "railway station mystery with mouse and owl protagonists",
        "garden caretaker dilemma with cat and dog protagonists",
        "island festival friendship with otter and owl protagonists",
        "desert expedition with fox and rabbit protagonists",
        "village sports rivalry with dog and cat protagonists",
        "snowfield shelter-sharing dilemma with rabbit and fox protagonists",
        "observatory mystery with owl and squirrel protagonists",
    )
    renderer_aware = os.getenv("ASTRA_GEMINI_RENDERER_AWARE_WRITING", "0") == "1"
    if renderer_aware:
        from astra_v2.renderer_aware_writing import RENDERER_AWARE_DOMAINS
        domains = RENDERER_AWARE_DOMAINS
    import hashlib
    # Fix the start once per batch, then cycle across distinct domains.
    # Hashing the growing excluded-ID set on every request previously allowed
    # the same domain to repeat while other domains received no candidates.
    seed = "|".join(str(item.get("content_id", ""))
                    for item in tuple(prior_stories)[:12] if isinstance(item, dict))
    rotation = (int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16)
                + len(prior_stories))
    chosen_domain = domains[rotation % len(domains)]
    prompt = (
        "Required distinct creative domain: " + chosen_domain + ". "
        "Do not use glassmakers, glassblowers, stained glass, kilns, "
        "glass workshops, or the title pattern The Glassmaker of. "
        "Write one genuinely original, coherent, family-safe short with exactly one or two recurring animal protagonist species supported by ASTRA Studio; no third species, even in the background. "
        "Vary motivations, emotional stakes, decisions and consequences. "
        "All protagonists and acting characters must be supported animals; do not "
        "include humans, children, human professions, humanoids, robots or clothing. "
        "Supported animal subjects: " + ", ".join(sorted(SUPPORTED_ANIMALS)) + ". "
        "Avoid complex machinery, bridge or cable repairs, large-gap jumps, "
        "rescue rigging, and simultaneous multi-prop actions. Keep each beat's "
        "physical action simple enough for the current animal puppet renderer. "
        "Use four cinematic story beats with fast cause-and-effect progression. "
        "Beat one cold-opens on a specific disruption, unanswered question and "
        "clear stakes; no greeting or slow preamble. Beat two shows an attempted "
        "solution, a concrete obstacle and a consequence. Beat three reveals a "
        "fair but surprising clue or reversal that changes the meaning of earlier "
        "events. Beat four resolves the opening question through a decisive action "
        "and a memorable emotional image. "
        "The consequence of each beat must directly cause the next beat's action; "
        "seed the twist clue before revealing it, and make the final payoff use "
        "that established clue rather than coincidence or a new object. "
        "Keep sentences punchy, visual and vivid. At least one beat speech MUST contain a character's actual spoken words inside double quotation marks, for example: The otter whispered, “Hold the lantern steady.” Do not merely describe speech or use indirect dialogue. "
        "Distinguish recurring voices through word choice and reactions, not long speeches. Give each named protagonist "
        "one stable personality trait, one immediate want, one pressure-triggered flaw, "
        "and a recognizable decision-making habit. Before drafting, privately assign "
        "each character a distinct speech signature: vocabulary, sentence rhythm, "
        "emotional directness and what they avoid saying. Dialogue from two characters "
        "must be distinguishable without dialogue tags; avoid interchangeable voices, "
        "generic inspirational lines and repeated catchphrases. Make each spoken line "
        "change the relationship, reveal a motive or force a choice. Keep traits, wants, "
        "speech signatures and relationships consistent across all four beats. "
        "Reveal personality through choices, not exposition. "
        "Never rename a character, swap their role, or reverse an established "
        "relationship between scenes. End beats one, two and "
        "three with a concrete unanswered question, looming consequence or new "
        "evidence that pulls directly into the next beat. Add occasional specific "
        "sound cues only when caused by visible action (a bell rings, ice cracks, "
        "paws scrape); do not output a detached sound-effects list. Every beat "
        "must change the situation, reveal character or add evidence. No filler, "
        "repeated exposition, generic moral or unexplained twist. "
        "Return only JSON keys title, question, answer, visual_bible, beats, "
        "central_conflict, decisive_choice, resolution. "
        "Describe the concrete causal conflict, decisive choice and resulting "
        "outcome as short factual phrases; avoid generic themes. "
        "visual_bible must contain style, animal characters, locations and objects. "
        "Character descriptions must name a supported animal species and describe "
        "natural animal appearance; do not add clothes, human roles or human anatomy. "
        "Each beat must include visual_prompt describing the exact simple animal "
        "action, expression, location and any single small prop. Each beat must "
        "also include story_environment, chosen exactly from: "
        + ", ".join(SCENES) + ". "
        "The environment must match the actual location in visual_prompt, and "
        "the exact story_environment token must appear in visual_prompt. "
        "Each visual_prompt describes one simple visible animal action in that "
        "environment. Across four beats, create at least three genuinely "
        "different shots through action, composition, location or a supported "
        "prop; do not create variety by changing animal tags. "
        "Each beat must also have headline, speech, visual, label, story_beat. "
        "Aim for 38-42 words per beat (154-168 total); each beat must contain 36-42 whitespace-separated words to meet the natural 50-59 second Shorts duration without slowing, padding or truncating narration. Count every beat before returning JSON and rewrite any beat outside this range; headline and label words do not count. "
        "visual must be one of the supported animal subjects and must match the "
        "animal explicitly named in visual_prompt. Keep at least one protagonist "
        "visual tag consistent across two or more beats; never change tags merely "
        "to satisfy variety. story_beat one of reveal, build, mechanism, twist, payoff. "
        "Use story_beat reveal for beat one and payoff for beat four; "
        "beats two and three must be build, mechanism or twist. "
        "Title 8-75 characters. "
        "Avoid recycled plots, copyrighted characters and recycled causal "
        "mechanisms, even if the species or props are changed. "
        "Before writing, invent a fresh causal mechanism different from "
        "these recent accepted, pending or batch-candidate narratives: "
        + json.dumps(recent_story_exclusions(prior_stories), ensure_ascii=False)
        + ". Avoid these additional exact published titles: "
        + json.dumps(sorted(excluded_titles)[:50], ensure_ascii=False) + "."
    )
    if renderer_aware:
        from astra_v2.renderer_aware_writing import (
            writing_guidance, recent_plot_exclusions, causal_diversity_guidance,
        )
        prompt += (writing_guidance() + recent_plot_exclusions(prior_stories)
                   + causal_diversity_guidance(rotation))
    else:
        prompt += background_scene_authoring_guidance()
    if premise is not None:
        if not isinstance(premise, dict) or premise.get("production_ready") is not False:
            raise ValueError("Premise must be an unapproved editorial-review candidate")
        if premise.get("review_status") == "needs_new_plot":
            if (premise.get("decision") != "not_approved"
                    or premise.get("eligible_for_automatic_publishing") is not False
                    or premise.get("required_next_action") != "invent_distinct_causal_plot_mechanism"
                    or "repeated_underlying_plot_mechanism" not in premise.get("review_issues", [])
                    or premise.get("story_beats") != []):
                raise ValueError("New-plot request must be sanitized and unapproved")
            prompt += (" The candidate was rejected for a repeated underlying plot mechanism. "
                       "Invent an entirely new causal plot mechanism, with new decisions, "
                       "consequences and ending; cosmetic changes are insufficient. "
                       "Do not reuse the rejected plot or claim editorial approval.")
        else:
            if premise.get("review_status") != "awaiting_editorial_review":
                raise ValueError("Premise must be an unapproved editorial-review candidate")
            beats = premise.get("story_beats")
            if not isinstance(beats, list) or len(beats) != 4 or any(not isinstance(x, str) or len(x) > 500 for x in beats):
                raise ValueError("Invalid premise beats")
            guidance = json.dumps({"premise_key": premise.get("premise_key"), "beats": beats}, ensure_ascii=False)
            if len(guidance) > 2600:
                raise ValueError("Premise exceeds prompt limit")
            prompt += (" Use this unapproved premise only as inspiration; independently rewrite "
                       "all dialogue, character decisions, setting details, causal mechanism and ending. "
                       "Do not copy its narration or claim approval. Premise: " + guidance)
    # responseJsonSchema accepts JSON Schema including additionalProperties.\n    # responseSchema uses the older Schema type and rejects this constraint.
    names = {"type": "object", "additionalProperties": {"type": "string"}}
    beat_schema = {"type": "object", "properties": {
        "headline": {"type": "string"}, "speech": {"type": "string"},
        "visual": {"type": "string", "enum": sorted(SUPPORTED_ANIMALS)},
        "story_environment": {"type": "string", "enum": sorted(SCENES)},
        "label": {"type": "string"},
        "story_beat": {"type": "string", "enum": sorted(ROLES)},
        "visual_prompt": {"type": "string"}},
        "required": ["headline", "speech", "visual", "story_environment",
                     "label", "story_beat", "visual_prompt"]}
    response_schema = {"type": "object", "properties": {
        "title": {"type": "string"}, "question": {"type": "string"},
        "answer": {"type": "string"},
        "central_conflict": {"type": "string"},
        "decisive_choice": {"type": "string"},
        "resolution": {"type": "string"},
        "beats": {"type": "array", "items": beat_schema, "minItems": 4, "maxItems": 4},
        "visual_bible": {"type": "object", "properties": {
            "style": {"type": "string"}, "characters": names,
            "locations": names, "objects": names},
            "required": ["style", "characters", "locations", "objects"]}},
        "required": ["title", "question", "answer", "beats", "visual_bible"]}
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json",
                             "responseJsonSchema": response_schema,
                             "temperature": 0.9, "maxOutputTokens": 4800}}).encode()
    # A second explicitly configured free-tier model may recover from a removed
    # model (404) or transient failures. Never bypass auth, quota or policy errors.
    fallback = os.getenv("ASTRA_GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", fallback):
        raise ValueError("Invalid Gemini fallback model")
    models = [model] + ([fallback] if fallback != model else [])
    result = None
    for model_index, active_model in enumerate(models):
        result = None
        req = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/models/" + active_model + ":generateContent",
            data=body, method="POST", headers={
                "x-goog-api-key": os.environ["GEMINI_API_KEY"],
                "Content-Type": "application/json"})
        # Free-tier endpoints can return short-lived 503 overloads. Retry with
        # bounded exponential backoff before falling through to the configured
        # secondary model; never relax editorial or publication gates.
        for attempt in range(5):
            try:
                with urllib.request.urlopen(req, timeout=45) as response:
                    result = json.load(response)
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 404 and model_index + 1 < len(models):
                    break
                if exc.code in (500, 502, 503, 504):
                    if attempt < 4:
                        time.sleep(min(16, 2 ** (attempt + 1)))
                        continue
                    if model_index + 1 < len(models):
                        break
                raise RuntimeError("Gemini HTTP " + str(exc.code) + " model=" + active_model) from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt < 4:
                    time.sleep(min(16, 2 ** (attempt + 1)))
                    continue
                if model_index + 1 < len(models):
                    break
                raise RuntimeError("Gemini transport failed: " + type(exc).__name__) from exc
        else:
            continue
        # A token-truncated response is not a completed story. Try the
        # explicitly configured secondary free model once before failing closed.
        if result is not None:
            candidates = result.get("candidates") or []
            if (candidates and candidates[0].get("finishReason") == "MAX_TOKENS"
                    and model_index + 1 < len(models)):
                result = None
                continue
            break
    if result is None:
        raise RuntimeError("Gemini exhausted configured free-tier models without a response")
    candidates = result.get("candidates") or []
    if not candidates:
        raise ValueError("Gemini returned no candidates")
    finish_reason = candidates[0].get("finishReason")
    if finish_reason not in (None, "STOP"):
        raise ValueError("Gemini response incomplete: finishReason=" + str(finish_reason))
    parts = (candidates[0].get("content") or {}).get("parts") or []
    data = json.loads("".join(part.get("text", "") for part in parts))
    title = data.get("title")
    beats = data.get("beats")
    if (not isinstance(title, str) or not 8 <= len(title) <= 75
            or title.casefold().strip() in excluded_titles
            or not isinstance(beats, list) or len(beats) != 4):
        raise ValueError("Generated story title or beat count invalid")
    # Gemini sometimes emits semantically correct but noncanonical labels.
    # Normalize only unambiguous spelling/case variants; never invent beats.
    for beat in beats:
        if isinstance(beat, dict):
            for field, allowed in (("visual", SUPPORTED_ANIMALS), ("story_beat", ROLES),
                                   ("story_environment", SCENES)):
                raw = beat.get(field)
                if isinstance(raw, str):
                    normalized = raw.strip().lower().replace("-", "_").replace(" ", "_")
                    if normalized in allowed:
                        beat[field] = normalized
    for beat in beats:
        _ensure_environment_token(beat)
    from astra_v2.omniroute import validate_beat_quality
    validate_beat_quality(beats, "Gemini")
    from astra_v2.story_pacing import validate_generated_story
    validate_generated_story(beats, "Gemini")
    for beat in beats:
        if not isinstance(beat, dict):
            raise ValueError("Invalid beat")
        for key in ("headline", "speech", "label"):
            limit = 320 if key == "speech" else 220
            if not isinstance(beat.get(key), str) or not 2 <= len(beat[key]) <= limit:
                raise ValueError("Invalid beat text")
        if (beat.get("visual") not in SUPPORTED_ANIMALS or beat.get("story_beat") not in ROLES
                or beat.get("story_environment") not in SCENES
                or not isinstance(beat.get("visual_prompt"), str)):
            raise ValueError("Invalid beat subject, environment, or narrative role")
    for key in ("question", "answer"):
        if not isinstance(data.get(key), str) or not 8 <= len(data[key]) <= 400:
            raise ValueError("Invalid story summary")
    import hashlib
    cid = "rayvan-gemini-" + hashlib.sha256(
        (title.casefold().strip() + "|" + data["answer"].casefold().strip()).encode()
    ).hexdigest()[:20]
    if cid in excluded_ids:
        raise ValueError("Duplicate story content")
    from astra_v2.shorts_novelty import is_near_duplicate
    from astra_v2.story_planning import planning_issues
    story = {
        "genre": "fiction", "kind": "microfiction",
        "production_ready": True, "content_id": cid,
        "title": title, "hook": beats[0]["headline"],
        "question": data["question"], "answer": data["answer"],
        "source": "", "keywords": ["original fiction", "short story"],
        "story_beats": [
            {**beat, "sub": "AN ORIGINAL RAYVAN STORY", "duration": 2.1}
            for beat in beats
        ],
    }
    # Optional during rollout: never synthesize causal claims from narration.
    # Only retain complete, bounded, explicit model annotations.
    causal_fields = ("central_conflict", "decisive_choice", "resolution")
    if all(isinstance(data.get(field), str)
           and 8 <= len(data[field].strip()) <= 240 for field in causal_fields):
        story.update({field: data[field].strip() for field in causal_fields})
    if "visual_bible" in data:
        bible = data["visual_bible"]
        if (not isinstance(bible, dict) or not isinstance(bible.get("style"), str)
                or not bible["style"].strip() or len(json.dumps(bible)) > 16000):
            raise ValueError("Invalid visual bible")
        for category in ("characters", "locations", "objects"):
            entries = bible.get(category)
            if not isinstance(entries, dict) or any(
                    not isinstance(k, str) or not k.strip()
                    or not isinstance(v, str) or not v.strip()
                    for k, v in entries.items()):
                raise ValueError("Invalid visual bible entities")
        story["visual_bible"] = bible
    # Model generation is not an originality guarantee. Validate the full
    # narration and reject known published/pending/reserved narratives.
    from astra_v2.story_forge import plot_fingerprint
    story["plot_fingerprint"] = plot_fingerprint([
        ("", beat["speech"], "", "") for beat in story["story_beats"]
    ])
    if planning_issues(story):
        raise ValueError("Generated story failed causal planning")
    from astra_v2.story_editorial import editorial_issues
    editorial = editorial_issues(story, prior_stories)
    if editorial:
        raise ValueError("Generated story failed editorial review: " + ",".join(editorial))
    if is_near_duplicate(story, prior_stories):
        raise ValueError("Generated story repeats narrative history")
    return story
