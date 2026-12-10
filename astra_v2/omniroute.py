"""Provider failover controller for ASTRA OmniRoute; zero-spend routes only."""
import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from collections import Counter

from astra_v2.openai_creative import VISUALS, ROLES, visual_subject_matches
from astra_v2.visual_artifact_library import SCENES
from astra_v2.renderer_aware_writing import background_scene_authoring_guidance, writing_guidance
from astra_v2.story_subject_taxonomy import SUBJECTS

PROMPT = (
    "Write one genuinely original, coherent, family-safe short story using "
    "exactly one or two recurring animal protagonist species supported by ASTRA Studio; "
    "no third animal species, even in the background. Vary settings, motivations, "
    "conflict types, emotional stakes and endings; avoid humans, "
    "humanoids, robots, clothing, complex machinery, bridge/cable repairs, "
    "large-gap jumps and simultaneous multi-prop actions. Ground each story "
    "in a concrete choice and consequence. Use four cinematic story beats, "
    "but make every beat a meaningful story turn rather than a summary. "
    "Beat one must cold-open on an immediate disruption, unanswered question "
    "and clear stakes; no greeting or setup preamble. Beat two must show a "
    "specific attempt, obstacle and consequence. Beat three must reveal a fair "
    "but surprising clue or reversal that changes the viewer's understanding. "
    "The consequence of each beat must directly cause the next beat's action; " +
    "seed the twist clue before revealing it, and make the final payoff use " +
    "that established clue rather than coincidence or a new object. " +
    "Beat four must resolve the opening question with a decisive action and "
    "an emotional final image. Keep momentum high: short punchy sentences, "
    "cause-and-effect, escalating consequences and vivid sensory detail. "
    "Include at least one brief, natural spoken line of character dialogue "
    "across the story; give recurring characters distinct voices through "
    "word choice and reactions, not long speeches. Give each named protagonist "
    "one stable personality trait, one immediate want, one pressure-triggered flaw, "
    "and a recognizable decision-making habit. Before drafting, privately assign "
    "each character a distinct speech signature: vocabulary, sentence rhythm, "
    "emotional directness and what they avoid saying. Dialogue from two characters "
    "must be distinguishable without dialogue tags; avoid interchangeable voices, "
    "generic inspirational lines and repeated catchphrases. Make each spoken line "
    "change the relationship, reveal a motive or force a choice. Keep traits, wants, "
    "speech signatures and relationships consistent across all four beats. Let "
    "choices reveal personality instead of explaining it. "
    "Do not rename a character, swap their role, or reverse an established relationship "
    "between scenes. End beats one, two and "
    "three with a concrete unanswered question, looming consequence or new "
    "piece of evidence that pulls directly into the next beat. Use occasional "
    "specific sound cues only when caused by visible action (a bell rings, "
    "ice cracks, paws scrape); never add a detached sound-effects list. "
    "Every beat must change the situation, reveal character or add evidence; "
    "no filler, repeated exposition or generic moral. Aim for 38-42 spoken words per beat (154-168 total) so natural narration can meet the real 50-59 second Shorts gate without padding. Count words as matches of [A-Za-z0-9']+ and keep each beat between 36 and 42 whitespace-separated tokens; avoid hyphenated or slash-joined terms so both counts agree. "
    "Return only JSON keys title, question, answer, beats. Each beat needs "
    "headline, speech, visual, visual_prompt, story_environment, label, story_beat. "
    "visual must be one of: " + ", ".join(sorted(VISUALS)) + ". It names the "
    "same animal explicitly shown in visual_prompt. Keep at least one main "
    "protagonist visual tag consistent across two or more beats; do not change "
    "tags merely for variety. story_environment must be exactly one of: "
    + ", ".join(SCENES) + ". The exact story_environment token must appear "
    "in visual_prompt. Every visual_prompt describes one simple visible "
    "animal action in that environment. Across four beats, create at least "
    "three genuinely different shots through action, composition, location or "
    "a supported prop; do not create variety by changing animal tags. "
    "Speech should aim for 38-42 words per beat, with 154-168 words total. "
    "story_beat one of reveal, build, mechanism, twist, payoff; beat one reveal, "
    "beat four payoff, middle beats build/mechanism/twist. Title 8-75 chars. "
    "Avoid copyrighted characters. "
)
PROMPT += writing_guidance() + " Prior titles to avoid: "



def validate_beat_quality(beats, provider="OmniRoute"):
    """Require supported animal subjects and explicit compositor environments."""
    if not isinstance(beats, list) or len(beats) != 4:
        raise ValueError(provider + " requires exactly four beats")
    if any(not isinstance(beat, dict) for beat in beats):
        raise ValueError(provider + " invalid beat")
    if any(len(str(beat.get("speech") or "").split()) < 12 for beat in beats):
        raise ValueError(provider + " narration needs at least 12 words per beat")
    visual_tags = []
    for beat in beats:
        visual = beat.get("visual")
        prompt = beat.get("visual_prompt")
        if visual not in VISUALS:
            raise ValueError(provider + " visual must name a supported animal subject")
        if not isinstance(prompt, str) or len(prompt.strip()) < 20:
            raise ValueError(provider + " requires a concrete visual_prompt")
        if not visual_subject_matches(visual, prompt):
            raise ValueError(provider + " visual tag does not match the depicted animal")
        environment = beat.get("story_environment")
        if environment not in SCENES:
            raise ValueError(provider + " requires a supported story_environment")
        if not re.search(r"\b" + re.escape(environment) + r"\b", prompt, re.I):
            raise ValueError(provider + " story_environment must appear in visual_prompt")
        visual_tags.append(visual)
    if len(set(visual_tags)) > 2:
        raise ValueError(provider + " must use at most two animal protagonist species")
    subject_patterns = dict(SUBJECTS)
    story_text = " ".join(
        str(beat.get(key) or "") for beat in beats
        for key in ("speech", "visual_prompt")
    )
    mentioned_animals = {
        species for species in VISUALS
        if re.search(subject_patterns[species], story_text, re.I)
    }
    if len(mentioned_animals) > 2 or not mentioned_animals.issubset(set(visual_tags)):
        raise ValueError(provider + " contains an untagged or third animal species")
    if not any(count >= 2 for count in Counter(visual_tags).values()):
        raise ValueError(provider + " must preserve a protagonist visual across beats")


def _enabled(name, secret):
    return os.getenv(name) == "1" and bool(os.getenv(secret))


def enabled():
    # Gemini is not assumed free merely because an API key exists. Require an
    # explicit repository-level confirmation before any text-generation call.
    gemini_free = os.getenv("ASTRA_GEMINI_FREE_CONFIRMED") == "1"
    return any((_enabled("ASTRA_GEMINI_ENABLED", "GEMINI_API_KEY") and gemini_free,
                _enabled("ASTRA_GROQ_ENABLED", "GROQ_API_KEY") and os.getenv("ASTRA_GROQ_FREE_CONFIRMED") == "1",
                _enabled("ASTRA_OPENROUTER_ENABLED", "OPENROUTER_API_KEY"),
                _enabled("ASTRA_NVIDIA_ENABLED", "NVIDIA_API_KEY") and os.getenv("ASTRA_NVIDIA_FREE_CONFIRMED") == "1"))


def _openai_compatible(provider, base_url, model, secret, excluded_titles, retry_guidance=""):
    prompt = PROMPT + retry_guidance + json.dumps(sorted(excluded_titles)[:100])
    request_body = {
        "model": model,
        "messages": [{"role": "system", "content": "Return valid JSON only. Follow schema exactly."},
                     {"role": "user", "content": prompt}],
        # Disable hidden reasoning: the task needs a complete story completion.
        "reasoning": {"enabled": False},
        "temperature": 0.55, "max_tokens": 4096
    }
    if model == "openrouter/free" or provider == "Groq":
        request_body["response_format"] = {"type": "json_object"}
    body = json.dumps(request_body).encode()
    req = urllib.request.Request(base_url, data=body, method="POST", headers={
        "Authorization": "Bearer " + os.environ[secret],
        "Content-Type": "application/json", "HTTP-Referer": "https://github.com/lokeshpuri9779-alt/media-utils",
        "X-Title": "ASTRA OmniRoute"})
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            result = json.load(response)
    except urllib.error.HTTPError as exc:
        # Preserve provider diagnostics without exposing credentials or request content.
        try:
            payload = json.loads(exc.read(4096).decode("utf-8", "replace"))
        except (ValueError, UnicodeError):
            payload = {}
        error = payload.get("error") if isinstance(payload, dict) else {}
        error = error if isinstance(error, dict) else {}
        code = re.sub(r"[^A-Za-z0-9_.-]", "", str(error.get("code", "")))[:80]
        message = re.sub(r"[\\r\\n\\t]+", " ", str(error.get("message", "")))
        message = re.sub(r"[^A-Za-z0-9 .,;:_/()'=-]", "", message)[:180]
        detail = (" code=" + code if code else "") + (" message=" + message if message else "")
        raise RuntimeError(provider + " HTTP " + str(exc.code) + detail) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(provider + " transport failed: " + type(exc).__name__) from exc
    choices = result.get("choices") or []
    message = choices[0].get("message") if choices and isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):
        # Some OpenAI-compatible providers return text as typed content parts.
        content = "".join(
            part.get("text", "") for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        )
    if not isinstance(content, str) or not content.strip():
        # Diagnostic only: never log prompts, generated text, or credentials.
        keys = ",".join(sorted(str(key) for key in result.keys())[:12])
        message_keys = ",".join(sorted(str(key) for key in message.keys())[:12]) if isinstance(message, dict) else "none"
        finish = choices[0].get("finish_reason") if choices and isinstance(choices[0], dict) else None
        error = result.get("error") if isinstance(result.get("error"), dict) else {}
        error_code = error.get("code", "none")
        raise ValueError(
            provider + " returned no text message"
            + " (response_keys=" + keys
            + ",message_keys=" + message_keys
            + ",finish_reason=" + str(finish)
            + ",error_code=" + str(error_code)[:60] + ")"
        )
    return json.loads(content.strip())


def _validate(data, provider, excluded_ids, excluded_titles, prior_stories):
    title, beats = data.get("title"), data.get("beats")
    if (not isinstance(title, str) or not 8 <= len(title) <= 75
            or title.casefold().strip() in excluded_titles
            or not isinstance(beats, list) or len(beats) != 4):
        raise ValueError(provider + " story title or beat count invalid")
    validate_beat_quality(beats, provider)
    from astra_v2.story_pacing import validate_generated_story
    validate_generated_story(beats, provider)
    for i, beat in enumerate(beats):
        if not isinstance(beat, dict):
            raise ValueError(provider + " invalid beat")
        for key in ("headline", "speech", "label"):
            limit = 320 if key == "speech" else 220
            if not isinstance(beat.get(key), str) or not 2 <= len(beat[key]) <= limit:
                raise ValueError(provider + " invalid beat text")
        if beat.get("story_beat") not in ROLES:
            raise ValueError(provider + " invalid narrative role")
        words = len(beat["speech"].split())
        if not 36 <= words <= 42:
            raise ValueError(provider + " narration word count invalid (36-42 words per beat)")
        if i == 0 and beat["story_beat"] != "reveal":
            raise ValueError(provider + " first beat must reveal")
        if i == 3 and beat["story_beat"] != "payoff":
            raise ValueError(provider + " final beat must pay off")
    for key in ("question", "answer"):
        if not isinstance(data.get(key), str) or not 8 <= len(data[key]) <= 400:
            raise ValueError(provider + " invalid story summary")
    cid = "rayvan-" + provider.lower() + "-" + hashlib.sha256(
        (title.casefold().strip() + "|" + data["answer"].casefold().strip()).encode()
    ).hexdigest()[:20]
    if cid in excluded_ids:
        raise ValueError(provider + " duplicate story identity")
    from astra_v2.shorts_novelty import is_near_duplicate
    from astra_v2.story_planning import planning_issues
    from astra_v2.story_forge import plot_fingerprint
    story = {"genre":"fiction","kind":"microfiction","production_ready":True,
        "content_id":cid,"title":title,"hook":beats[0]["headline"],
        "question":data["question"],"answer":data["answer"],"source":"",
        "keywords":["original science fiction","short story"],
        "story_beats":[{**beat,"sub":"AN ORIGINAL RAYVAN STORY","duration":2.1} for beat in beats]}
    story["plot_fingerprint"] = plot_fingerprint([("", b["speech"], "", "") for b in story["story_beats"]])
    issues = planning_issues(story)
    if issues:
        raise ValueError(provider + " failed causal planning")
    from astra_v2.story_editorial import editorial_issues
    editorial = editorial_issues(story, prior_stories)
    if editorial:
        raise ValueError(provider + " failed editorial review: " + ",".join(editorial))
    if is_near_duplicate(story, prior_stories):
        raise ValueError(provider + " repeats narrative history")
    return story



def _narration_retry_guidance(data):
    """Build count-aware corrections using the same tokenization as validation."""
    beats = data.get("beats") if isinstance(data, dict) else None
    counts = []
    if isinstance(beats, list):
        for index, beat in enumerate(beats[:4], 1):
            speech = beat.get("speech", "") if isinstance(beat, dict) else ""
            counts.append(len(re.findall(r"[a-z0-9']+", str(speech).casefold())))
    instructions = []
    for index, count in enumerate(counts, 1):
        if count < 36:
            instructions.append(f"Beat {index} currently has {count} words: add at least {36-count}; target 40.")
        elif count > 42:
            instructions.append(f"Beat {index} currently has {count} words: remove at least {count-42}; target 40.")
        else:
            instructions.append(f"Beat {index} currently has {count} words: keep it within 36-42; target 40.")
    if len(counts) != 4:
        instructions.append("Return exactly four beats, each with 36-42 words.")
    return (
        "\\nCORRECTION REQUIRED: Rewrite the narration using these measured deficits: "
        + " ".join(instructions)
        + " Count words with [a-z0-9']+ after case-folding. Aim for 40 words per beat "
        "and 160 total; each beat must be 36-42 and total must be 154-168. "
        "Do not pad with repetition. Preserve causal continuity, dialogue, scene hooks, "
        "originality and JSON schema. Every beat MUST include headline, speech, visual, "
        "visual_prompt, story_environment, label, and story_beat. Each visual_prompt must "
        "describe one concrete, simple visible action by the same supported animal in its "
        "supported story_environment; include the exact token as 'Environment tag: "
        "<story_environment>'. Never omit visual_prompt, use human actors, abstract signal "
        "graphics, unsupported interactions or a third animal.\\n"
    )

def generate(excluded_ids, excluded_titles, prior_stories=(), premise=None):
    """Try enabled providers in configured order; never relax publication gates."""
    order = [x.strip().lower() for x in os.getenv(
        "ASTRA_OMNIROUTE_ORDER", "gemini,groq,openrouter,nvidia").split(",") if x.strip()]
    if premise is not None and "gemini" not in order:
        raise ValueError("Premise-guided generation requires configured Gemini provider")
    errors = []
    for provider in order:
        try:
            if (provider == "gemini"
                    and _enabled("ASTRA_GEMINI_ENABLED", "GEMINI_API_KEY")
                    and os.getenv("ASTRA_GEMINI_FREE_CONFIRMED") == "1"):
                from astra_v2.omniroute_gemini import generate as gemini_generate
                story = gemini_generate(excluded_ids, excluded_titles, prior_stories, premise=premise)
                if story:
                    print("ASTRA_OMNIROUTE_PROVIDER=gemini")
                    return story
            elif premise is not None:
                continue
            elif (provider == "groq" and _enabled("ASTRA_GROQ_ENABLED", "GROQ_API_KEY")
                  and os.getenv("ASTRA_GROQ_FREE_CONFIRMED") == "1"):
                retry_guidance = ""
                for attempt in range(3):
                    data = _openai_compatible("Groq", "https://api.groq.com/openai/v1/chat/completions",
                        os.getenv("ASTRA_GROQ_MODEL", "openai/gpt-oss-120b"),
                        "GROQ_API_KEY", excluded_titles, retry_guidance=retry_guidance)
                    try:
                        story = _validate(data, "Groq", excluded_ids, excluded_titles, prior_stories)
                    except ValueError as exc:
                        reason = str(exc)
                        narration_length_error = (
                            "narration word count invalid" in reason
                            or "narration must be 36-42 words per beat" in reason
                            or "narration must total 154-168 words" in reason
                        )
                        environment_error = "story_environment must appear in visual_prompt" in reason
                        visual_contract_error = any(marker in reason for marker in (
                            "requires a concrete visual_prompt",
                            "visual tag does not match the depicted animal",
                            "visual must name a supported animal subject",
                            "requires a supported story_environment",
                            "contains an untagged or third animal species",
                            "must use at most two animal protagonist species",
                        ))
                        if attempt < 2 and (narration_length_error or environment_error or visual_contract_error):
                            retry_guidance = _narration_retry_guidance(data)
                            continue
                        raise
                    print("ASTRA_OMNIROUTE_PROVIDER=groq")
                    return story
            elif provider == "nvidia" and _enabled("ASTRA_NVIDIA_ENABLED", "NVIDIA_API_KEY"):
                if os.getenv("ASTRA_NVIDIA_FREE_CONFIRMED") != "1":
                    raise ValueError("NVIDIA free-tier confirmation required")
                model = os.getenv("ASTRA_NVIDIA_MODEL", "").strip()
                if not model or not all(c.isalnum() or c in "/._-" for c in model):
                    raise ValueError("NVIDIA model must be explicitly configured")
                data = _openai_compatible("NVIDIA", "https://integrate.api.nvidia.com/v1/chat/completions",
                    model, "NVIDIA_API_KEY", excluded_titles)
                story = _validate(data, "NVIDIA", excluded_ids, excluded_titles, prior_stories)
                print("ASTRA_OMNIROUTE_PROVIDER=nvidia")
                return story
            elif provider == "openrouter" and _enabled("ASTRA_OPENROUTER_ENABLED", "OPENROUTER_API_KEY"):
                model = os.getenv("ASTRA_OPENROUTER_MODEL", "openrouter/free")
                if model != "openrouter/free" and not model.endswith(":free"):
                    raise ValueError("OpenRouter model must be openrouter/free or use :free to enforce zero-spend policy")
                retry_guidance = ""
                for attempt in range(3):
                    data = _openai_compatible("OpenRouter", "https://openrouter.ai/api/v1/chat/completions",
                        model, "OPENROUTER_API_KEY", excluded_titles, retry_guidance=retry_guidance)
                    try:
                        story = _validate(data, "OpenRouter", excluded_ids, excluded_titles, prior_stories)
                    except ValueError as exc:
                        reason = str(exc)
                        narration_length_error = (
                            "narration word count invalid" in reason
                            or "narration must be 36-42 words per beat" in reason
                            or "narration must total 154-168 words" in reason
                            or "narration needs at least 12 words per beat" in reason
                        )
                        if narration_length_error and isinstance(data, dict):
                            diagnostic_beats = data.get("beats")
                            if isinstance(diagnostic_beats, list):
                                whitespace_counts = [
                                    len(str(beat.get("speech") or "").split())
                                    if isinstance(beat, dict) else 0
                                    for beat in diagnostic_beats
                                ]
                                validator_counts = [
                                    len(re.findall(r"[a-z0-9']+", str(beat.get("speech") or "").casefold()))
                                    if isinstance(beat, dict) else 0
                                    for beat in diagnostic_beats
                                ]
                                print("ASTRA_OPENROUTER_NARRATION_COUNTS=" + json.dumps({
                                    "whitespace": whitespace_counts,
                                    "validator": validator_counts,
                                }, sort_keys=True))
                        environment_error = "story_environment must appear in visual_prompt" in reason
                        visual_contract_error = any(marker in reason for marker in (
                            "requires a concrete visual_prompt",
                            "visual tag does not match the depicted animal",
                            "visual must name a supported animal subject",
                            "requires a supported story_environment",
                            "contains an untagged or third animal species",
                            "must use at most two animal protagonist species",
                        ))
                        if attempt < 2 and (narration_length_error or environment_error or visual_contract_error):
                            if narration_length_error:
                                print("ASTRA_OPENROUTER_WORD_COUNT_RETRY=" + str(attempt + 1))
                            if environment_error:
                                print("ASTRA_OPENROUTER_ENVIRONMENT_TAG_RETRY=" + str(attempt + 1))
                            if visual_contract_error:
                                print("ASTRA_OPENROUTER_VISUAL_CONTRACT_RETRY=" + str(attempt + 1))
                            retry_guidance = (
                                "\nCORRECTION REQUIRED: Rewrite the entire story. Each of the four speech fields "
                                "aim for 38-42 words counted by [A-Za-z0-9']+ and keep each beat between 36 and 42 "
                                "whitespace-separated tokens; keep the complete story between 154 and 168 spoken words. Avoid hyphenated or slash-joined terms. Count "
                                "each beat separately and keep the total between 154 and 168 words; do not shorten the narration. Every beat MUST include "
                                "headline, speech, visual, visual_prompt, story_environment, label, and story_beat. "
                                "The visual field must be one supported animal species tag and must match the "
                                "animal explicitly described in visual_prompt. The visual_prompt must be a "
                                "non-empty concrete description of one simple visible action by that same "
                                "animal in the beat's story_environment, using only supported poses and "
                                "reusable props. Choose a supported story_environment and copy its exact value "
                                "verbatim into visual_prompt as 'Environment tag: <story_environment>.' "
                                "Never omit visual_prompt. Never use human actors. Never add an untagged third animal, "
                                "use abstract signal graphics, or describe unsupported interactions. Preserve "
                                "causal continuity, originality, the required JSON schema, and all safety rules.\n"
                            )
                            continue
                        raise
                    print("ASTRA_OMNIROUTE_PROVIDER=openrouter")
                    return story
        except (RuntimeError, ValueError, KeyError, json.JSONDecodeError) as exc:
            safe = str(exc)[:120]
            errors.append(provider + ":" + safe)
            print("ASTRA_OMNIROUTE_PROVIDER_FAILED=" + provider + ":" + safe)
    if errors:
        raise RuntimeError("All enabled OmniRoute providers failed: " + ";".join(errors)[:350])
    return None
