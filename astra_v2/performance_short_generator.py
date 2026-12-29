"""Flexible-scene Gemini generator for review-only RAYVAN Shorts.

This path is isolated from the legacy four-beat generator. It uses only the
configured Gemini API key and never enables paid fallback, production approval,
rendering, or publishing.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

from astra_v2.performance_short_contract import (
    RENDERER_PROPS, SCENE_ROLES, premise_fingerprint, to_renderer_beats, validate_short_outline,
)
from astra_v2.story_planning import planning_issues


def enabled() -> bool:
    return (
        os.getenv("ASTRA_GEMINI_ENABLED") == "1"
        and os.getenv("ASTRA_GEMINI_FREE_CONFIRMED") == "1"
        and bool(os.getenv("GEMINI_API_KEY"))
    )


def _schema() -> dict:
    from astra_v2.visual_artifact_library import SCENES
    scene = {
        "type": "object",
        "properties": {
            "role": {"type": "string", "enum": list(SCENE_ROLES)},
            "duration_seconds": {"type": "number"},
            "narration": {"type": "string", "minLength": 8},
            "speech": {"type": "string", "minLength": 8},
            "headline": {"type": "string", "minLength": 8},
            "visual": {"type": "string"},
            "label": {"type": "string", "minLength": 8},
            "story_environment": {"type": "string", "enum": list(SCENES)},
            "story_beat": {"type": "string", "minLength": 8},
            "action": {"type": "string", "minLength": 3},
            "visual_prompt": {"type": "string", "minLength": 8},
            "camera": {"type": "string", "minLength": 8},
            "environment": {"type": "string", "minLength": 8},
            "required_props": {"type": "array", "items": {"type": "string"}},
            "story_prop": {"type": "string", "enum": ["none", *RENDERER_PROPS]},
            "transition_question": {"type": "string", "minLength": 8},
        },
        "required": [
            "role", "duration_seconds", "narration", "speech", "headline",
            "visual", "label", "story_environment", "story_beat", "action",
            "visual_prompt", "camera", "environment", "required_props", "story_prop",
        ],
    }
    premise = {
        "type": "object",
        "properties": {key: {"type": "string"} for key in (
            "central_conflict", "failed_attempt", "causal_discovery", "resolution"
        )},
        "required": ["central_conflict", "failed_attempt", "causal_discovery", "resolution"],
    }
    scorecard = {
        "type": "object",
        "properties": {key: {"type": "integer"} for key in (
            "originality", "hook", "emotional_payoff", "progression",
            "visual_clarity", "audience_fit"
        )},
        "required": [
            "originality", "hook", "emotional_payoff", "progression",
            "visual_clarity", "audience_fit",
        ],
    }
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "character_bible": {"type": "string", "minLength": 15, "maxLength": 240},
            "question": {"type": "string"},
            "answer": {"type": "string"},
            "premise": premise,
            "scenes": {"type": "array", "items": scene, "minItems": 4, "maxItems": 12},
            "scorecard": scorecard,
            "hard_failures": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["title", "character_bible", "question", "answer", "premise", "scenes", "scorecard", "hard_failures"],
    }


def _prompt(history=(), creative_brief="") -> str:
    from astra_v2.openai_creative import VISUALS
    from astra_v2.visual_artifact_library import SCENES
    from astra_v2.performance_short_contract import MIN_SECONDS, MAX_SECONDS
    exclusions = []
    for item in list(history)[-20:]:
        if isinstance(item, dict):
            exclusions.append({
                key: str(item.get(key, ""))[:180]
                for key in ("title", "central_conflict", "decisive_choice", "resolution")
                if item.get(key)
            })
    return (
        "Create ONE original animated micro-story for RAYVAN. This is a performance-first "
        "YouTube Short, not a generic moral tale. Build a concrete visual hook immediately, "
        "escalating cause and effect, an earned reversal, a decisive climax and a satisfying "
        "final image. Use a flexible 4–12 scenes, selecting the count that best serves the "
        "story rather than padding to a template. The opening role must be hook or reveal; "
        "the final role must be payoff or cta; use valid intermediate roles as needed. "
        "Aim for 55–60 seconds when the story supports it, but there is NO minimum duration; "
        "any positive total up to and including 60 seconds is valid. Never pad a story to reach "
        "the target. Choose natural scene durations that add up cleanly. Keep narration proportionate to each "
        "scene, without padding or abrupt cuts. Every scene must materially change the "
        "situation. No filler, repeated "
        "actions, interchangeable dialogue, unexplained coincidence or recycled plot "
        "mechanisms. The premise must describe a specific conflict, failed attempt, causal "
        "discovery and resolution. A new species, prop or setting does NOT make an old "
        "causal mechanism original. Invent a different cause-and-effect chain from these "
        "recent stories: " + json.dumps(exclusions, ensure_ascii=False) + ". "
        "Use supported animal subjects only from: " + ", ".join(sorted(VISUALS)) + ". "
        "Choose one exact renderer-supported story_environment token from: " + ", ".join(SCENES) + ". Every scene must include story_environment exactly equal to one of those tokens. Also provide a descriptive environment of at least eight characters for each scene. Never omit either environment field. "
        "Choose exactly ONE canonical animal species token from the supported list and use that exact same literal `visual` field value in every scene (for example, `fox` in every scene, never `fox` in one scene and `red fox` or another species label elsewhere). Do not vary, decorate, pluralize or synonymize the `visual` field. The protagonist species must remain identical throughout; no humans, clothing, humanoids or "
        "other animal species. Supply one precise character_bible (fur/feathers, colors, markings, eyes and body proportions) and repeat that exact description verbatim in every visual_prompt. Keep it identical across all scenes. "
        "Every visual_prompt must explicitly show the protagonist and the exact "
        "story_environment token, and describe one clear, filmable action. List every "
        "essential prop in required_props and name each required prop verbatim in its "
        "visual_prompt. For each scene choose story_prop as exactly one renderer-supported prop "
        "or none; supported prop ids: " + ", ".join(RENDERER_PROPS) + ". This exact "
        "prop id controls the object drawn in the foreground. If a prop is used, choose "
        "its id and include its visible name in visual_prompt and required_props. Props "
        "must be visibly present in the scenes where used. Default story_prop to none "
        "unless that exact supported object is central to the scene and clearly named "
        "in visual_prompt. Never choose a prop merely because narration mentions it. "
        "Use these exact visibility names: box=box/chest/package/parcel/gift/present; "
        "book=book/letter/pages/scroll; ball=ball/orb/marble; flower=flower/bouquet/rose; "
        "lantern=lantern/lamp/light; key=key; bell=bell/chime; compass=compass/navigation dial; "
        "shield=shield/badge; rocket=rocket/spaceship; heart=heart/valentine; "
        "wrench=wrench/spanner; clock=clock/timepiece. If none is visibly named, use none. "
        "Do not rely "
        "on narration to make an absent object appear. Camera framing must make the action "
        "and props legible. Each scene needs distinct narration/speech, a concise headline, and a non-empty label of at least eight characters (use a clear 2–4 word scene caption; never return an empty label). "
        "an action of at least three characters, camera and environment descriptions of at least eight characters, and a story_beat of at least eight characters. Never return empty or undersized required fields. A transition_question may be omitted; if included, make it a natural forward-driving question. Include at least one brief "
        "natural dialogue line. The final scene must visibly resolve the opening question. "
        "The separate question field is the final spoken engagement CTA: make it a concise, natural, story-specific question that invites viewers to share what they would do or noticed; do not use a generic like/follow request. The answer field briefly states the actual payoff. "
        "Score honestly: originality /25, hook /20, emotional_payoff /15, progression /15, "
        "visual_clarity /15, audience_fit /10. Set hard_failures for any serious defect; do "
        "not inflate scores to pass. Return only schema-conforming JSON. "
        + ("Creative brief: " + creative_brief[:1200] if creative_brief else "")
    )


def generate(prior_stories=(), excluded_fingerprints=(), creative_brief=""):
    """Generate one unapproved candidate. Never renders or publishes."""
    if not enabled():
        return None
    model = os.getenv("ASTRA_GEMINI_MODEL", "gemini-3.5-flash-lite")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", model):
        raise ValueError("Invalid Gemini model")
    body = json.dumps({
        "contents": [{"parts": [{"text": _prompt(prior_stories, creative_brief)}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": _schema(),
            "temperature": 0.95,
            "maxOutputTokens": 5200,
        },
    }).encode("utf-8")
    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent",
        data=body,
        method="POST",
        headers={
            "x-goog-api-key": os.environ["GEMINI_API_KEY"],
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            result = json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError("Gemini HTTP " + str(exc.code) + " model=" + model) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError("Gemini transport failed: " + type(exc).__name__) from exc
    candidates = result.get("candidates") or []
    if not candidates or candidates[0].get("finishReason") not in (None, "STOP"):
        raise ValueError("Gemini returned no complete candidate")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    data = json.loads("".join(part.get("text", "") for part in parts))
    if not isinstance(data, dict) or not isinstance(data.get("title"), str):
        raise ValueError("Invalid performance story response")
    title = data["title"].strip()
    if not 8 <= len(title) <= 90:
        raise ValueError("Invalid performance story title")
    outline = {key: data.get(key) for key in (
        "premise", "scenes", "scorecard", "hard_failures", "character_bible"
    )}
    validation = validate_short_outline(outline, history=excluded_fingerprints)
    if not validation["valid"]:
        raise ValueError("Performance story failed contract or score gate")
    for field in ("question", "answer"):
        if not isinstance(data.get(field), str) or not 8 <= len(data[field].strip()) <= 400:
            raise ValueError("Invalid performance story " + field)
    beats = to_renderer_beats(outline)
    candidate_id = "rayvan-perf-" + validation["premise_fingerprint"][:20]
    story = {
        "genre": "fiction",
        "kind": "performance_short_candidate",
        "format_profile": "shorts_v3_flexible_scene",
        "production_ready": False,
        "approved": False,
        "eligible_for_automatic_publishing": False,
        "published": False,
        "content_id": candidate_id,
        "title": title,
        "hook": beats[0]["headline"],
        "question": data["question"].strip(),
        "answer": data["answer"].strip(),
        "source": "gemini_performance_short_generator",
        "keywords": ["original animated story", "RAYVAN", "YouTube Shorts"],
        "premise": outline["premise"],
        "character_bible": data["character_bible"].strip(),
        "story_cast": [outline["scenes"][0]["visual"]],
        "story_environment": outline["scenes"][0]["story_environment"],
        "central_conflict": outline["premise"]["central_conflict"],
        "decisive_choice": outline["premise"]["causal_discovery"],
        "resolution": outline["premise"]["resolution"],
        "performance_scenes": outline["scenes"],
        "story_beats": beats,
        "performance_scorecard": outline["scorecard"],
        "performance_hard_failures": list(outline.get("hard_failures") or []),
        "performance_validation": validation,
        "visual_duration_seconds": validation["duration_seconds"],
        "plot_fingerprint": validation["premise_fingerprint"],
    }
    issues = planning_issues(story)
    if issues:
        raise ValueError("Performance story failed planning: " + ",".join(issues))
    return story


def _read_history(path):
    if not path:
        return []
    from pathlib import Path
    raw = Path(path).read_text(encoding="utf-8")
    if not raw.strip():
        return []
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else [data]
    except json.JSONDecodeError:
        return [json.loads(line) for line in raw.splitlines() if line.strip()]


def _history_fingerprints(history):
    """Collect valid archived plot hashes and hashes from structured premises."""
    fingerprints = set()
    for item in history:
        if not isinstance(item, dict):
            continue
        archived = item.get("plot_fingerprint")
        if isinstance(archived, str) and re.fullmatch(r"[0-9a-fA-F]{64}", archived):
            fingerprints.add(archived.lower())
        premise = item.get("premise")
        if isinstance(premise, dict):
            try:
                fingerprints.add(premise_fingerprint(premise))
            except ValueError:
                pass
    return sorted(fingerprints)


def main(argv=None):
    """Generate exactly one review-only candidate and packet when explicitly enabled."""
    import argparse
    from pathlib import Path
    from astra_v2.performance_short_review_packet import build_packet

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", default=None, help="JSON or JSONL of recent story records")
    parser.add_argument("--output", required=True, help="Candidate JSON output")
    parser.add_argument("--packet", required=True, help="Review packet JSON output")
    parser.add_argument("--queue", default=None, help="Optional local review queue JSON to update atomically")
    parser.add_argument("--brief", default="", help="Optional creative direction")
    args = parser.parse_args(argv)
    if not enabled():
        raise SystemExit(
            "ASTRA_GEMINI_ENABLED=1, ASTRA_GEMINI_FREE_CONFIRMED=1 and "
            "GEMINI_API_KEY are required; no files written"
        )
    history = _read_history(args.history)
    fingerprints = _history_fingerprints(history)
    candidate = generate(history, fingerprints, args.brief)
    if candidate is None:
        raise SystemExit("Generation disabled; no files written")
    packet = build_packet([candidate])
    queue_result = None
    if args.queue:
        from astra_v2.performance_short_intake import persist_packet
        queue_result = persist_packet(args.queue, packet)
    candidate_path = Path(args.output)
    packet_path = Path(args.packet)
    candidate_path.parent.mkdir(parents=True, exist_ok=True)
    packet_path.parent.mkdir(parents=True, exist_ok=True)
    candidate_path.write_text(json.dumps(candidate, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    packet_path.write_text(json.dumps(packet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("ASTRA_PERFORMANCE_SHORT_REVIEW_ONLY=" + json.dumps({
        "candidate_id": candidate["content_id"],
        "scene_count": len(candidate["performance_scenes"]),
        "duration_seconds": candidate["visual_duration_seconds"],
        "approved": False,
        "production_ready": False,
        "rendered": False,
        "published": False,
        "queue_updated": bool(args.queue),
        "queue_count": queue_result["count"] if queue_result is not None else None,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    main()
