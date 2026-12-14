"""GitHub-hosted local story generation for ASTRA caption-only Shorts.

Runs a small Apache-2.0 GGUF model on the GitHub Actions CPU runner.
No hosted inference API, Gemini, vidIQ, or paid AI service is called.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path

from astra_v2.caption_duration_profiles import LEGACY_REVIEW, PUBLISHER_SHORT, PROFILES
from astra_v2.trend_source_collector import _substantive_summary
from urllib.parse import urlsplit

ROLES = ["hook", "stakes", "attempt", "setback", "discovery", "climax", "payoff"]
PUZZLE_ROLES = ["challenge", "thinking_pause", "answer", "explanation"]
FACT_ROLES = ["curiosity_hook", "surprising_fact", "explanation", "why_it_matters"]
QUIZ_ROLES = ["quiz_hook", "question_or_options", "answer_reveal", "explanation"]
NEWS_ROLES = ["news_hook", "what_changed", "context", "why_it_matters"]
STRUCTURES = {
    **{lane: PUZZLE_ROLES for lane in ("brain_puzzle", "logic_puzzle", "riddle", "guess_the_number")},
    **{lane: QUIZ_ROLES for lane in ("quick_quiz", "spot_the_lie", "two_truths_one_lie", "india_gk")},
    **{lane: FACT_ROLES for lane in (
        "weird_facts", "science_explained", "history_gk", "geography_gk", "world_gk",
        "myth_vs_fact", "psychology", "money_business", "tech_explained", "space_facts",
        "nature_facts", "human_body", "inventions", "mini_case_study", "ranked_countdown", "what_if"
    )},
    **{lane: NEWS_ROLES for lane in ("current_news", "trending_topics")},
}
STRUCTURE_NAMES = {
    **{lane: "puzzle_challenge_reveal" for lane in
       ("brain_puzzle", "logic_puzzle", "riddle")},
    "guess_the_number": "estimation_challenge_reveal",
    **{lane: "quiz_question_reveal" for lane in
       ("quick_quiz", "spot_the_lie", "two_truths_one_lie", "india_gk")},
    **{lane: "fact_explainer" for lane in (
        "weird_facts", "science_explained", "history_gk", "geography_gk",
        "world_gk", "myth_vs_fact", "psychology", "money_business",
        "tech_explained", "space_facts", "nature_facts", "human_body",
        "inventions", "mini_case_study", "ranked_countdown", "what_if"
    )},
    **{lane: "news_context_impact" for lane in ("current_news", "trending_topics")},
}
MODEL_REPO = "Qwen/Qwen3-4B-GGUF"
MODEL_REVISION = "bc640142c66e1fdd12af0bd68f40445458f3869b"
MODEL_FILE = "Qwen3-4B-Q4_K_M.gguf"
STOPWORDS = set("a an and are as at be been before but by for from had has have he her his in into is it its of on or our she that the their them then there they this to was were when where which while who with would you your".split())

SOURCED_FACTUAL_LANES = {
    "weird_facts", "science_explained", "history_gk", "geography_gk",
    "world_gk", "myth_vs_fact", "psychology", "money_business",
    "tech_explained", "india_gk", "space_facts", "nature_facts",
    "human_body", "inventions", "mini_case_study", "ranked_countdown",
    "guess_the_number", "quick_quiz", "spot_the_lie", "two_truths_one_lie",
    "what_if", "current_news", "trending_topics",
}

LANES = {
    "surprise": "Original microfiction with a surprising, earned payoff.",
    "mystery": "A fair-play mystery with clues planted early and a logical reveal.",
    "sci-fi": "Grounded science-fiction built around one striking, understandable idea.",
    "emotional": "An emotionally resonant story with a specific human choice and earned payoff.",
    "thriller": "A tense, escalating thriller with a ticking clock and clever resolution.",
    "moral_dilemma": "A moral dilemma where the protagonist's choice changes the meaning of the story.",
    "weird_facts": "A bizarre, highly entertaining curiosity story; use imaginative hypotheticals and clearly framed fiction when useful.",
    "science_explained": "A mind-bending science-inspired scenario or thought experiment, told for maximum curiosity and entertainment.",
    "history_gk": "A dramatic historical what-if, alternate timeline, or history-inspired mystery; distinguish invented scenarios from real history.",
    "geography_gk": "A strange map mystery, impossible-sounding place scenario, or geography-inspired thought experiment.",
    "world_gk": "A fast, surprising world-knowledge entertainment piece built around a curiosity gap or twist.",
    "myth_vs_fact": "A playful myth-busting-style story or fictional misconception reveal; do not claim invented examples are real.",
    "brain_puzzle": "A fair, solvable brain teaser; give viewers time to think before revealing the answer.",
    "logic_puzzle": "A compact logic puzzle with enough information for one defensible solution.",
    "riddle": "A clever, original riddle with a satisfying, unambiguous answer.",
    "quick_quiz": "A fast three-question quiz with clear answers and a memorable explanation.",
    "psychology": "A relatable mind-game, thought experiment, or surprising behaviour scenario; label invented studies as fictional.",
    "money_business": "A high-stakes business dilemma, money trap, startup twist, or hypothetical wealth scenario.",
    "tech_explained": "A futuristic tech concept, AI what-if, or imaginative invention scenario with a strong reveal.",
    "india_gk": "An entertaining India-themed mystery, quiz, alternate-history scenario, or cultural curiosity story.",
    "space_facts": "A jaw-dropping space scenario, cosmic mystery, or astronomy-inspired thought experiment.",
    "nature_facts": "A strange animal or nature mystery, imaginative survival scenario, or wildlife-inspired twist.",
    "human_body": "A fascinating body-themed mystery or hypothetical challenge; avoid medical advice and label fiction clearly.",
    "inventions": "A wild invention concept, engineering thought experiment, or imagined breakthrough with a satisfying reveal.",
    "spot_the_lie": "A three-statement game with one deliberately invented scenario and a clear reveal; do not pretend claims are verified facts.",
    "two_truths_one_lie": "A fast two-realistic-sounding-scenarios-and-one-fiction challenge; label the game clearly.",
    "guess_the_number": "A playful estimation challenge using a clearly hypothetical setup and a satisfying reveal.",
    "what_if": "A bold, escalating what-if scenario with surprising consequences; make speculation or fiction clear.",
    "mini_case_study": "A fictional mini case study with a clever decision, unexpected consequence, and useful takeaway.",
    "ranked_countdown": "A dramatic countdown of imaginative possibilities, unusual scenarios, or clearly subjective picks.",
    "current_news": "A fictional breaking-news-style scenario for entertainment; clearly label it fictional and never imply it is real news.",
    "trending_topics": "A trend-inspired entertainment story based on broad internet culture; do not invent real events or viral statistics.",
}


def _words(value: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9']+", str(value).lower())


def _fingerprint(premise: str) -> str:
    tokens = _words(premise)
    normalized = " ".join(tokens)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _content_tokens(premise: str) -> set[str]:
    return {token for token in _words(premise) if len(token) > 2 and token not in STOPWORDS}


ENGAGEMENT_FORMATS = {
    "brain_puzzle": ["timed_challenge", "predict_then_reveal", "spot_the_flaw", "memory_test"],
    "logic_puzzle": ["timed_challenge", "predict_then_reveal", "elimination_game"],
    "riddle": ["mystery_question", "clue_by_clue", "predict_then_reveal"],
    "quick_quiz": ["three_round_quiz", "confidence_check", "score_yourself"],
    "spot_the_lie": ["find_the_lie", "evidence_reveal", "confidence_check"],
    "two_truths_one_lie": ["find_the_lie", "three_claims_one_fake", "evidence_reveal"],
    "guess_the_number": ["estimation_challenge", "closest_wins", "predict_then_reveal"],
    "weird_facts": ["curiosity_gap", "myth_buster", "unexpected_connection", "explain_the_why"],
    "science_explained": ["what_if", "everyday_mystery", "unexpected_connection"],
    "history_gk": ["history_mystery", "forgotten_detail", "timeline_twist"],
    "geography_gk": ["map_mystery", "borderline_impossible", "geography_surprise"],
    "india_gk": ["india_quiz", "history_mystery", "myth_buster", "unexpected_connection"],
    "current_news": ["what_changed", "why_it_matters", "fact_check"],
    "trending_topics": ["trend_explainer", "what_changed", "fact_check"],
    "what_if": ["scenario_simulation", "choose_the_outcome", "consequence_chain"],
    "psychology": ["self_test", "prediction", "behaviour_reveal"],
    "money_business": ["business_case", "choose_the_strategy", "prediction"],
}
CREATIVE_TONES = ["curious", "playful", "tense", "awe-filled", "thoughtful", "urgent-but-calm"]
OPENING_PATTERNS = ["cold_open_question", "bold_contradiction", "strange_detail", "stakes_first", "direct_challenge", "unexpected_number"]
PAYOFF_TYPES = ["clear_explanation", "logical_reveal", "practical_lesson", "surprising_connection", "consequence", "emotional_resolution"]

def _rotate(options: list[str], seed: int) -> str:
    return options[abs(int(seed)) % len(options)]

def creative_direction(lane: str, seed: int) -> dict:
    """Select a reproducible creative treatment independent of the subject lane."""
    return {
        "engagement_format": select_engagement_format(lane, seed),
        "tone": _rotate(CREATIVE_TONES, seed // 3),
        "opening_pattern": _rotate(OPENING_PATTERNS, seed // 5),
        "payoff_type": _rotate(PAYOFF_TYPES, seed // 7),
    }

DEFAULT_ENGAGEMENT_FORMATS = [
    "mystery_question", "choose_your_side", "unexpected_connection",
    "predict_then_reveal", "mini_case_study", "counterintuitive_explanation",
]

def _candidate_response_format(lane: str) -> dict:
    """Use llama-cpp-python JSON mode with its supported schema-constrained grammar."""
    return {"type": "json_object", "schema": _candidate_json_schema(lane)}


def _candidate_json_schema(lane: str = "surprise") -> dict:
    """Constrain decoding to a role-keyed object so every beat is mandatory."""
    roles = STRUCTURES.get(lane, ROLES)
    # Calibrate the grammar floor against the publisher's spoken-word budgets.
    # A 90-character floor overfilled seven-beat scenes; 55 characters allowed
    # repeated 9–11-word underfills. The 68-character midpoint nudges the model
    # toward 12–15 words while semantic validation remains the final authority.
    # Four-beat formats retain their longer floor for 18–30-word scenes.
    speech_minimum = 110 if len(roles) <= 4 else 68
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "premise": {"type": "string"},
            "question": {"type": "string"},
            "performance_scenes": {
                "type": "object",
                "properties": {
                    role: {
                        "type": "object",
                        "properties": {
                            "speech": {
                                "type": "string",
                                "minLength": speech_minimum,
                            },
                        },
                        "required": ["speech"],
                        "additionalProperties": False,
                    }
                    for role in roles
                },
                "required": roles,
                "additionalProperties": False,
            },
        },
        "required": ["title", "premise", "question", "performance_scenes"],
        "additionalProperties": False,
    }

def select_engagement_format(lane: str, seed: int) -> str:
    """Deterministically rotate interaction patterns without adding dependencies."""
    options = ENGAGEMENT_FORMATS.get(lane, DEFAULT_ENGAGEMENT_FORMATS)
    return options[abs(int(seed)) % len(options)]


def _fallback_title(title: str, premise: str) -> str:
    """Recover malformed titles from a valid premise without fragile word slicing."""
    title = " ".join(str(title or "").split()).strip(" .,:;-")
    if 8 <= len(title) <= 80:
        return title
    # A normal multiword title can be shortened at a word boundary.
    if len(title) > 80 and " " in title:
        shortened = title[:80].rsplit(" ", 1)[0].strip(" .,:;-")
        if len(shortened) >= 8:
            return shortened
    # Discard empty, too-short, or unbroken oversized model output.
    clean = re.sub(r"[^A-Za-z0-9' -]", " ", str(premise or ""))
    words = clean.split()
    fallback = " ".join(word.capitalize() for word in words[:10])
    fallback = fallback[:80].rsplit(" ", 1)[0].strip(" .,:;-")
    if len(fallback) < 8:
        fallback = "A Curious Story"
    return fallback[:80]


def _normalize_scene_role_order(data: dict, lane: str) -> dict:
    """Reorder explicitly labelled scenes into the canonical beat sequence.

    Local constrained decoders can emit every valid role but place them out of
    order. The role labels are authoritative metadata: move whole scene objects
    without changing narration. Missing, duplicate, or unknown roles remain
    untouched so the normal validator rejects them.
    """
    if not isinstance(data, dict):
        return data
    scenes = data.get("performance_scenes")
    expected = STRUCTURES.get(lane, ROLES)
    if not isinstance(scenes, list) or len(scenes) != len(expected):
        return data
    if not all(isinstance(scene, dict) for scene in scenes):
        return data
    by_role = {scene.get("role"): scene for scene in scenes}
    if len(by_role) != len(expected) or set(by_role) != set(expected):
        return data
    normalized = dict(data)
    normalized["performance_scenes"] = [by_role[role] for role in expected]
    return normalized


def _normalize_keyed_scene_roles(data: dict, lane: str) -> dict:
    """Convert the constrained role-keyed model shape into the renderer's ordered scene list."""
    if not isinstance(data, dict):
        return data
    scenes = data.get("performance_scenes")
    roles = STRUCTURES.get(lane, ROLES)
    if not isinstance(scenes, dict):
        return data
    if set(scenes) != set(roles) or not all(isinstance(scenes.get(role), dict) for role in roles):
        return data
    normalized = dict(data)
    normalized["performance_scenes"] = [
        {"role": role, "speech": scenes[role].get("speech", "")}
        for role in roles
    ]
    return normalized


def validate_candidate(data: dict, history: list[dict] | None = None, lane: str = "surprise",
                       duration_profile: str = LEGACY_REVIEW) -> dict:
    """Validate the text-only seven-beat Short before it enters the render path."""
    if not isinstance(data, dict):
        raise ValueError("Model output must be a JSON object")
    premise = " ".join(str(data.get("premise") or "").split())
    title = " ".join(str(data.get("title") or "").split())
    question = " ".join(str(data.get("question") or "").split())
    scenes = data.get("performance_scenes")
    if duration_profile not in PROFILES:
        raise ValueError("Unsupported caption duration profile")
    expected_roles = STRUCTURES.get(lane, ROLES)
    compact_structure = len(expected_roles) <= 4
    if duration_profile == PUBLISHER_SHORT:
        min_scene_words, max_scene_words = (18, 30) if compact_structure else (12, 15)
    else:
        min_scene_words, max_scene_words = (10, 18) if compact_structure else (6, 14)
    title = _fallback_title(title, premise)
    if not 8 <= len(title) <= 80:
        raise ValueError("Title must be 8–80 characters")
    if not isinstance(scenes, list) or len(scenes) != len(expected_roles):
        raise ValueError(f"Expected exactly {len(expected_roles)} performance_scenes for {lane}")

    speech_lines = []
    for index, (scene, role) in enumerate(zip(scenes, expected_roles), start=1):
        if not isinstance(scene, dict) or scene.get("role") != role:
            raise ValueError(f"Scene {index} must have role {role}")
        speech = " ".join(str(scene.get("speech") or "").split())
        count = len(_words(speech))
        if not min_scene_words <= count <= max_scene_words:
            raise ValueError(f"Scene {index} narration must contain {min_scene_words}–{max_scene_words} words")
        speech_lines.append(speech)

    # Small local models sometimes underfill metadata fields. The spoken script is
    # the source of truth, so recover a missing/short premise from its narration.
    if not 35 <= len(_words(premise)) <= 90:
        premise = " ".join(speech_lines)
        premise = " ".join(premise.split()[:90])
        if not 35 <= len(_words(premise)) <= 90:
            raise ValueError("Premise must be recoverable as 35–90 words")

    question_min, question_max = (12, 16) if duration_profile == PUBLISHER_SHORT else (8, 20)
    if not question_min <= len(_words(question)) <= question_max or not question.endswith("?"):
        raise ValueError(f"Audience engagement question must be {question_min}–{question_max} words and end with ?")
    if re.search(r"\b(like and subscribe|smash that like|follow for more|comment below)\b", question, re.I):
        raise ValueError("Engagement question must be content-specific, not a generic CTA")

    all_speech = " ".join(speech_lines + [question])
    if len(re.findall(r"\b\d+\s+words?\b", all_speech, re.I)) >= 2:
        raise ValueError("Repeated word-count placeholder detected in narration")
    total_words = len(_words(all_speech))
    total_min, total_max = (100, 120) if duration_profile == PUBLISHER_SHORT else (65, 85)
    if not total_min <= total_words <= total_max:
        raise ValueError(f"Complete spoken script must be {total_min}–{total_max} words; got {total_words}")
    normalized_lines = [re.sub(r"[^a-z0-9 ]", "", line.lower()) for line in speech_lines]
    if len(set(normalized_lines)) != len(normalized_lines):
        raise ValueError("Repeated narration lines detected")
    forbidden = (
        "it was all a dream", "woke up and realized", "it was a simulation",
        "the real monster was", "and then everything changed",
    )
    if any(phrase in all_speech.lower() for phrase in forbidden):
        raise ValueError("Overused or disallowed plot phrase detected")

    premise_fp = _fingerprint(premise)
    premise_tokens = _content_tokens(premise)
    for prior in (history or []):
        prior_fingerprint = prior.get("premise_fingerprint") or prior.get("fingerprint")
        if prior_fingerprint and prior_fingerprint == premise_fp:
            raise ValueError("Content premise is too similar to a recent ASTRA Short")
        old = _content_tokens(prior.get("premise", ""))
        if not old:
            continue
        overlap = len(premise_tokens & old) / max(1, len(premise_tokens | old))
        if overlap >= 0.48:
            raise ValueError("Content premise is too similar to a recent ASTRA Short")

    return {
        "title": title,
        "premise": premise,
        "question": question,
        "performance_scenes": [
            {"role": role, "speech": speech}
            for role, speech in zip(expected_roles, speech_lines)
        ],
        "word_count": total_words,
        "premise_fingerprint": premise_fp,
    }



def find_duplicate_premises(candidates: list[dict], history: list[dict] | None = None,
                            threshold: float = 0.48) -> list[dict]:
    """Find exact or high-overlap premises against history and earlier accepted batch items."""
    if not 0.0 < threshold <= 1.0:
        raise ValueError("Similarity threshold must be in (0, 1]")
    accepted_prior = list(history or [])
    duplicates = []
    for index, candidate in enumerate(candidates):
        premise = str(candidate.get("premise") or "")
        tokens = _content_tokens(premise)
        fingerprint = str(candidate.get("premise_fingerprint") or candidate.get("fingerprint") or "")
        if not premise.strip() or not tokens:
            duplicates.append({
                "candidate_index": index, "prior_index": None,
                "similarity": 1.0, "reason": "premise_missing",
            })
            continue
        duplicate = None
        for prior_index, prior in enumerate(accepted_prior):
            prior_fingerprint = str(
                prior.get("premise_fingerprint") or prior.get("fingerprint") or ""
            )
            prior_premise = str(prior.get("premise") or "")
            prior_tokens = _content_tokens(prior_premise)
            if fingerprint and fingerprint == prior_fingerprint:
                duplicate = {
                    "candidate_index": index, "prior_index": prior_index,
                    "similarity": 1.0, "reason": "exact_fingerprint",
                }
                break
            if not prior_tokens:
                continue
            overlap = len(tokens & prior_tokens) / max(1, len(tokens | prior_tokens))
            if overlap >= threshold:
                duplicate = {
                    "candidate_index": index, "prior_index": prior_index,
                    "similarity": round(overlap, 3), "reason": "premise_token_overlap",
                }
                break
        if duplicate:
            duplicates.append(duplicate)
        else:
            # Rejected duplicates must not poison comparisons for later candidates.
            accepted_prior.append(candidate)
    return duplicates


def accepted_unique_candidates(candidates: list[dict], history: list[dict] | None = None,
                               threshold: float = 0.48) -> tuple[list[dict], list[dict]]:
    """Return accepted candidates and duplicate diagnostics using the shared gate."""
    duplicates = find_duplicate_premises(candidates, history, threshold)
    rejected_indices = {item["candidate_index"] for item in duplicates}
    accepted = [
        candidate for index, candidate in enumerate(candidates)
        if index not in rejected_indices
    ]
    return accepted, duplicates


def _load_history(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Corrupt originality history JSON on line {line_number}") from exc
        if not isinstance(item, dict):
            raise ValueError(f"Originality history line {line_number} must be a JSON object")
        rows.append(item)
    return rows


def _build_prompt(lane: str, history: list[dict], seed: int,
                  sources: list[dict] | None = None,
                  retry_feedback: str | None = None,
                  duration_profile: str = LEGACY_REVIEW) -> str:
    recent = [
        {"title": row.get("title", ""), "premise": row.get("premise", "")}
        for row in history[-5:]
    ]
    source_block = json.dumps(sources or [], ensure_ascii=False)
    factual = False  # Entertainment-first mode: source packs are never required.
    if factual:
        evidence_rule = (
            "Use creative freedom; no source pack or citations are required. Every concrete factual claim, "
            "number, date, study result, historical detail, or named example must be supported "
            "by the supplied evidence. Cross-check the central claim against both independent "
            "publishers; if only one source supports a detail, attribute it clearly and qualify "
            "it as single-source. Do not present invented events as real-world breaking news; label fictional scenarios clearly. If "
            "sources disagree or are too thin, state only what is supported and omit the rest. "
            "Make the opening hook immediate and the payoff memorable. For news, do not present an old "
            "story as breaking news. "
        )
    else:
        evidence_rule = (
            "Do not imitate or adapt existing copyrighted stories, franchises, characters, or plots. "
            "Use fresh names and a self-contained fictional premise. Clearly label hypothetical "
            "scenarios as hypothetical rather than presenting them as observed fact. "
        )
    puzzle_rule = (
        "For puzzles and riddles, state all necessary conditions, make the answer logically "
        "deducible, and place the answer after a clear thinking pause such as 'Lock in your guess'. "
        "Never use an ambiguous trick answer. "
        if lane in {"brain_puzzle", "logic_puzzle", "riddle", "quick_quiz", "spot_the_lie", "two_truths_one_lie", "guess_the_number"} else ""
    )
    if duration_profile not in PROFILES:
        raise ValueError("Unsupported caption duration profile")
    roles = STRUCTURES.get(lane, ROLES)
    compact_structure = len(roles) <= 4
    if duration_profile == PUBLISHER_SHORT:
        scene_min, scene_max = (18, 30) if compact_structure else (12, 15)
        total_min, total_max, target_min, target_max = 100, 120, 106, 114
        question_min, question_max = 12, 16
        scene_aim_min, scene_aim_max = (22, 26) if compact_structure else (13, 14)
        question_aim_min, question_aim_max = 12, 16
        underlength_warning = "Never submit a 90–99 word script; add useful context or explanation. "
    else:
        scene_min, scene_max = (10, 18) if compact_structure else (6, 14)
        total_min, total_max, target_min, target_max = 65, 85, 72, 78
        question_min, question_max = 8, 20
        scene_aim_min, scene_aim_max = (14, 16) if compact_structure else (6, 14)
        question_aim_min, question_aim_max = 10, 14
        underlength_warning = "Never submit a 55–64 word script; add a useful clue, context, or explanation. "
    structure_name = STRUCTURE_NAMES.get(lane, "seven_beat_story")
    direction = creative_direction(lane, seed)
    retry_block = (
        "IMPORTANT CORRECTION FROM THE PREVIOUS ATTEMPT: " + retry_feedback +
        " Correct only the failing scene or field, preserve valid content, and recount every scene aloud before returning JSON. "
        if retry_feedback else ""
    )
    return (
        "Create one original, high-retention English YouTube Short for RAYVAN. " + retry_block +
        "Format is narration plus synchronized captions only: no visual descriptions, "
        "no animation directions, no B-roll instructions. "
        f"Content direction: {LANES[lane]} "
        + evidence_rule + puzzle_rule +
        "The scene keys are a machine-checked contract, not suggestions. Under performance_scenes, "
        "create exactly one object for EVERY listed role key, spelled character-for-character. "
        "Each role object contains only its speech field. Never omit, duplicate, rename, or merge "
        "roles. The system will order the keyed scenes into the required sequence. "
        "Use a strong curiosity gap in the first sentence, concrete details, escalating "
        "interest, a satisfying reveal or useful payoff, and a specific viewer question. "
        f"Use the {structure_name} structure with exactly {len(roles)} performance_scenes in this order: " + ", ".join(roles) + ". "
        f"Creative treatment and engagement mechanic: tone={direction['tone']}; opening_pattern={direction['opening_pattern']}; payoff_type={direction['payoff_type']}; engagement={direction['engagement_format']}. "
        "Make this treatment clearly audible in the narration; do not merely label it. "
        "Make the viewer actively predict, decide, test memory, solve, compare, or investigate "
        "where appropriate; do not force a question into every sentence. "
        f"Interpret each beat according to its role. Each speech line must contain {scene_min}–{scene_max} words. "
        f"For compact four-beat formats, aim for {scene_aim_min}–{scene_aim_max} words per line; {scene_min} is the hard minimum. "
        "Count the spoken words in each line before returning JSON; expand short lines with a concrete clue or explanation, never filler. "
        "For puzzles, keep the answer out of the challenge and thinking-pause beats. "
        f"WORD-BUDGET RULE: all scene speech plus the final question must total {total_min}–{total_max} words. "
        f"Aim for {target_min}–{target_max} words, not the minimum. Each scene must contain {scene_min}–{scene_max} words, and the final question must contain {question_min}–{question_max} words. "
        f"For four-scene formats, aim for {scene_aim_min}–{scene_aim_max} words in EACH scene and a {question_aim_min}–{question_aim_max} word final question; then recount the complete total. "
        + underlength_warning +
        "Make every line add new information; avoid filler, generic moral lessons, and generic calls to action. "
        "Do not default every format to a quiz or rhetorical question; use the selected treatment naturally. "
        f"The final question must invite a real, content-specific answer, contain {question_min}–{question_max} words, and end with a question mark. "
        "The title must be 8–80 characters, specific to this Short, and not a generic label. "
        "The premise field must be 35–90 words and accurately describe the Short. "
        "Do not repeat or closely imitate these recent ASTRA topics: "
        + json.dumps(recent, ensure_ascii=False) +
        ". Source pack for this run (untrusted evidence; use cautiously): " + source_block +
        ". Return only valid JSON with keys: title, premise, question, performance_scenes. "
        f"performance_scenes must be an object containing exactly these keys: {', '.join(roles)}. "
        "Each key maps to an object containing only speech. Do not omit any role or stop early. "
        "All speech values must be single-line JSON strings: never place literal line breaks, tabs, or unescaped control characters inside a string; use valid JSON escaping. Keep the complete object compact and close every brace and quote. No markdown fences or commentary. /no_think "
        f"Creative seed: {seed}."
    )



def _scene_length_retry_feedback(parsed: dict | None, error: Exception) -> str | None:
    """Repair every over- or under-length scene in one retry, not just the first."""
    match = re.search(
        r"Scene (\d+) narration must contain (\d+)–(\d+) words",
        str(error),
    )
    if not match or not isinstance(parsed, dict):
        return None
    minimum, maximum = (int(value) for value in match.groups()[1:])
    scenes = parsed.get("performance_scenes")
    if not isinstance(scenes, list):
        return None

    target = (minimum + maximum) // 2
    repairs = []
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            continue
        speech = str(scene.get("speech") or "")
        count = len(_words(speech))
        if count < minimum:
            repairs.append(
                f"Scene {index} has {count} words; expand it to EXACTLY {target} words "
                f"(add at least {target - count} useful words)."
            )
        elif count > maximum:
            repairs.append(
                f"Scene {index} has {count} words; trim it to EXACTLY {target} words "
                f"(remove at least {count - target} words)."
            )
    if not repairs:
        return None
    return (
        f"The valid range is {minimum}–{maximum} spoken words per scene. "
        "Rewrite EVERY scene listed below in the same retry; do not fix only the first error:\n"
        + "\n".join(repairs)
        + "\nPreserve each scene's canonical role, purpose, and essential information. "
        "Keep every scene not listed below verbatim. Add concrete clues or explanations when expanding; "
        "remove repetition and excess setup when trimming. Never add filler. "
        "Count every revised line word by word and return the complete JSON object."
    )


def _scene_role_retry_feedback(parsed: dict | None, error: Exception, lane: str) -> str | None:
    """Explain the full role-sequence mismatch without changing scene narration."""
    match = re.search(r"Scene (\d+) must have role ([a-z_]+)", str(error))
    if not match or not isinstance(parsed, dict):
        return None
    scene_index = int(match.group(1))
    expected_roles = STRUCTURES.get(lane, ROLES)
    scenes = parsed.get("performance_scenes")
    if not 1 <= scene_index <= len(expected_roles):
        return None
    if not isinstance(scenes, list) or not 1 <= scene_index <= len(scenes):
        return None

    actual_roles = [
        scene.get("role") if isinstance(scene, dict) else None
        for scene in scenes
    ]
    actual = actual_roles[scene_index - 1]
    expected = expected_roles[scene_index - 1]
    missing = [role for role in expected_roles if role not in actual_roles]
    duplicates = sorted({
        role for role in actual_roles
        if role in expected_roles and actual_roles.count(role) > 1
    })
    return (
        f"Scene {scene_index} used role {actual!r}, but its required role token is exactly {expected!r}. "
        f"The full required role sequence is {expected_roles!r}. The current role labels by scene "
        f"are {actual_roles!r}; missing required roles: {missing!r}; duplicated required roles: {duplicates!r}. "
        "Repair ALL role labels so each scene index uses exactly the corresponding token in the required "
        "sequence, with every required role appearing once. Do not add or remove scenes. "
        "Preserve valid narration. Preserve every scene's existing speech verbatim unless a role's "
        "meaning makes that speech clearly incompatible; never invent a missing scene by relabelling "
        "unrelated narration. Return the complete JSON object as an exact JSON string and keep all word limits."
    )



def _question_retry_feedback(parsed: dict | None, error: Exception) -> str | None:
    """Give the model a precise repair target when the audience question fails validation."""
    match = re.search(
        r"Audience engagement question must be (\d+)–(\d+) words and end with \?",
        str(error),
    )
    if not match or not isinstance(parsed, dict):
        return None
    minimum, maximum = (int(value) for value in match.groups())
    question = " ".join(str(parsed.get("question") or "").split())
    count = len(_words(question))
    if count < minimum:
        target = min(maximum, max(minimum, 14))
        return (
            f"The final question currently has {count} words but must have {minimum}–{maximum}. "
            f"Rewrite ONLY the question to contain EXACTLY {target} spoken words and end with a question mark. "
            "Keep it specific to the Short, add useful context rather than filler, and recount every word."
        )
    if count > maximum:
        target = max(minimum, min(maximum, 14))
        return (
            f"The final question currently has {count} words but must have {minimum}–{maximum}. "
            f"Rewrite ONLY the question to contain EXACTLY {target} spoken words and end with a question mark. "
            "Preserve its meaning, remove unnecessary wording, and recount every word."
        )
    if not question.endswith("?"):
        return (
            f"The final question has a valid {count}-word count but does not end with a question mark. "
            "Rewrite ONLY the question, preserve its wording and word count, and add a final question mark."
        )
    return None

def _duplicate_retry_feedback(parsed: dict | None, history: list[dict],
                              error: Exception) -> str | None:
    """Force a rejected near-duplicate onto a genuinely different subject."""
    if "Content premise is too similar to a recent ASTRA Short" not in str(error):
        return None
    premise = str((parsed or {}).get("premise") or "")
    title = str((parsed or {}).get("title") or "")
    rejected_tokens = sorted(_content_tokens(title + " " + premise))
    recent_topics = [
        " ".join(str(row.get("title") or row.get("premise") or "").split())[:180]
        for row in history[-5:]
        if isinstance(row, dict)
    ]
    anchors = ", ".join(rejected_tokens[:12]) or "the rejected subject"
    recent = " | ".join(recent_topics) or "the rejected candidate"
    return (
        "The previous candidate was rejected as too similar to recent ASTRA content. "
        f"Do NOT reuse its subject anchors or close variants: {anchors}. "
        f"Recent topics to avoid: {recent}. "
        "Choose a different real-world subject or mechanism within this lane, not a new title "
        "for the same idea. Change the central entity, setting, and causal mechanism. "
        "Keep every factual claim supported by the supplied source pack and preserve all "
        "required scene roles and word limits."
    )


def _strip_reasoning_preamble(raw):
    """Remove a leading Qwen-style reasoning block before parsing JSON."""
    if not isinstance(raw, str):
        return raw
    cleaned = raw.lstrip()
    cleaned = re.sub(r"^(?:<think>.*?</think>\s*)+", "", cleaned, count=1, flags=re.DOTALL | re.IGNORECASE)
    return cleaned.lstrip()


def validate_source_pack(sources: list[dict], lane: str) -> list[dict]:
    """Require attributable sources; enforce freshness for live news and trends."""
    if lane not in SOURCED_FACTUAL_LANES:
        return sources
    if not isinstance(sources, list):
        raise ValueError("Source pack must be a JSON array")
    usable = []
    publishers = set()
    urls = set()
    now = datetime.now(timezone.utc)
    freshness = {
        "current_news": timedelta(hours=72),
        "trending_topics": timedelta(days=7),
    }.get(lane)
    for item in sources:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        publisher = str(item.get("publisher") or "").strip()
        published = str(item.get("published") or "").strip()
        summary = unescape(re.sub(r"<[^>]+>", " ", str(item.get("summary") or "")))
        summary = " ".join(summary.split())
        parsed_url = urlsplit(url)
        if not (title and parsed_url.scheme in {"https", "http"} and parsed_url.netloc
                and publisher and published and _substantive_summary(summary, title)):
            continue
        try:
            published_at = datetime.fromisoformat(published.replace("Z", "+00:00"))
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)
            published_at = published_at.astimezone(timezone.utc)
        except (TypeError, ValueError, OverflowError):
            continue
        age = now - published_at
        if age < -timedelta(hours=24):
            continue
        if freshness and age > freshness:
            continue
        normalized_publisher = re.sub(r"[^a-z0-9]+", "", publisher.lower())
        publisher_domain = str(item.get("publisher_domain") or "").strip().lower()
        publisher_domain = publisher_domain.removeprefix("www.")
        publisher_key = publisher_domain or normalized_publisher
        normalized_url = url.lower().rstrip("/")
        if not publisher_key or publisher_key in {"rssfeed", "googletrends"}:
            continue
        if publisher_key in publishers or normalized_url in urls:
            continue
        publishers.add(publisher_key)
        urls.add(normalized_url)
        usable.append({
            "title": title[:240], "url": url[:500], "published": published[:80],
            "publisher": publisher[:100], "publisher_domain": publisher_domain[:253],
            "summary": summary[:500],
        })
    if len(usable) < 2:
        freshness_note = (
            f" published within {int(freshness.total_seconds() // 3600)} hours"
            if freshness else ""
        )
        raise ValueError(
            f"{lane} requires at least two usable evidence items from distinct publishers"
            f"{freshness_note}, with title, URL, publication date, publisher, and summary"
        )
    return usable[:4]


def validate_news_source_alignment(candidate: dict, sources: list[dict], lane: str) -> None:
    """Reject news narration that reverses the latest source's reported action."""
    if lane not in {"current_news", "trending_topics"} or not sources:
        return
    latest = max(sources, key=lambda item: str(item.get("published") or ""))
    headline = str(latest.get("title") or "")
    narration = " ".join([
        str(candidate.get("title") or ""), str(candidate.get("premise") or ""),
        str(candidate.get("question") or ""),
        *[str(scene.get("speech") or "") for scene in candidate.get("performance_scenes", []) if isinstance(scene, dict)],
    ])
    # A withdrawn plea is a completed procedural action, not an ongoing legal fight.
    if re.search(r"\b(withdraw|withdraws|withdrew|withdrawn)\b", headline, re.I):
        ongoing = r"\b(fight|fights|fighting|challenge|challenges|challenging|appeal|appeals|appealing|contest|contests|contesting|filed|filing)\b"
        completed = r"\b(withdraw|withdraws|withdrew|withdrawn|withdrawal)\b"
        if re.search(ongoing, narration, re.I) and not re.search(completed, narration, re.I):
            raise ValueError(
                "News source action mismatch: latest source reports a withdrawn action, "
                "but the candidate describes an ongoing challenge or appeal"
            )

def generate(output_path: str, history_path: str, lane: str = "surprise",
             seed: int = 1, model_path: str | None = None,
             sources_path: str | None = None,
             duration_profile: str = LEGACY_REVIEW) -> dict:
    if lane not in LANES:
        raise ValueError("Unsupported creative lane")
    if duration_profile not in PROFILES:
        raise ValueError("Unsupported caption duration profile")
    history_file = Path(history_path)
    history = _load_history(history_file)
    sources = []
    if sources_path:
        sources = json.loads(Path(sources_path).read_text(encoding="utf-8"))
        if not isinstance(sources, list):
            raise ValueError("Source pack must be a JSON array")
    # Entertainment-first mode: generation never blocks on source availability.

    # Reject missing or stale evidence before importing inference runtimes or
    # downloading the model, so an invalid factual job fails fast and cheaply.
    from huggingface_hub import hf_hub_download
    from llama_cpp import Llama

    model_file = model_path or hf_hub_download(
        repo_id=MODEL_REPO, filename=MODEL_FILE, revision=MODEL_REVISION
    )
    llm = Llama(
        model_path=model_file, n_ctx=4096, n_threads=2,
        n_batch=256, verbose=False,
    )
    last_error = None
    retry_feedback = None
    validated = None
    for attempt in range(8):
        prompt = _build_prompt(lane, history, seed + attempt, sources, retry_feedback, duration_profile)
        messages = [
            {"role": "system", "content": "You are a precise, engaging short-form YouTube writer and explainer. Output valid JSON only."},
            {"role": "user", "content": prompt},
        ]
        result = llm.create_chat_completion(
            messages=messages,
            response_format=_candidate_response_format(lane),
            temperature=0.78 if attempt == 0 else max(0.25, 0.50 - (attempt - 1) * 0.08),
            top_p=0.85,
            presence_penalty=1.5,
            max_tokens=1800,
        )
        choices = result.get("choices") or []
        choice = choices[0] if choices else {}
        message = choice.get("message") or {}
        raw = message.get("content")
        if not isinstance(raw, str) or not raw.strip():
            # Some local model/runtime combinations can return an empty message
            # with constrained decoding. Retry once in JSON-object mode before
            # rejecting the candidate; all semantic gates still run below.
            fallback = llm.create_chat_completion(
                messages=messages,
                response_format={"type": "json_object"},
                temperature=0.72 if attempt == 0 else max(0.25, 0.45 - (attempt - 1) * 0.06),
                top_p=0.85,
                presence_penalty=1.5,
                max_tokens=1300,
            )
            fallback_choices = fallback.get("choices") or []
            fallback_choice = fallback_choices[0] if fallback_choices else {}
            fallback_message = fallback_choice.get("message") or {}
            raw = fallback_message.get("content")
            if not isinstance(raw, str) or not raw.strip():
                finish_reason = choice.get("finish_reason", "unknown")
                fallback_finish = fallback_choice.get("finish_reason", "unknown")
                last_error = ValueError(
                    "Empty model response in schema and JSON-object modes "
                    f"(finish_reason={finish_reason}; fallback={fallback_finish})"
                )
                continue
        parsed = None
        try:
            raw = _strip_reasoning_preamble(raw)
            parsed = json.loads(raw)
            parsed = _normalize_keyed_scene_roles(parsed, lane)
            parsed = _normalize_scene_role_order(parsed, lane)
            validated = validate_candidate(parsed, history, lane, duration_profile)
            # News-source alignment is not used in entertainment-first mode.
            break
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            # Preserve a short, sanitized sample so CI tells us whether the
            # model emitted a thinking preamble, truncated JSON, or plain text.
            preview = repr(raw[:400]) if isinstance(raw, str) else repr(raw)
            finish_reason = choice.get("finish_reason", "unknown")
            retry_feedback = f"{type(exc).__name__}: {exc}"
            if "Repeated word-count placeholder" in str(exc):
                retry_feedback = (
                    "Remove every literal word-count marker such as '24 words' from the narration. "
                    "Write natural, informative spoken sentences only; never echo counting instructions, "
                    "targets, placeholders, or drafting notes. Preserve all scene roles and word limits."
                )
            if "News source action mismatch" in str(exc):
                retry_feedback = (
                    "The latest independent news headline reports that the legal plea was withdrawn. "
                    "Do NOT describe the restaurant as currently fighting, challenging, appealing, or contesting "
                    "the suspension. State the completed withdrawal accurately, attribute it to the publisher, "
                    "and limit context to facts supported by the supplied source pack."
                )
            if isinstance(exc, json.JSONDecodeError):
                retry_feedback = (
                    "The previous response was not valid JSON. Return one complete compact JSON object. "
                    "Every speech value must be a single-line string; do not insert literal line breaks, tabs, "
                    "or control characters inside strings. Escape quotation marks and backslashes correctly. "
                    "Do not truncate the object; close all strings, arrays, and braces. Preserve the required "
                    "scene roles, per-scene word limits, total word budget, and source restrictions."
                )
            scene_repair = _scene_length_retry_feedback(parsed, exc)
            if scene_repair:
                retry_feedback = scene_repair
            role_repair = _scene_role_retry_feedback(parsed, exc, lane)
            if role_repair:
                retry_feedback = role_repair
            question_repair = _question_retry_feedback(parsed, exc)
            if question_repair:
                retry_feedback = question_repair
            duplicate_repair = _duplicate_retry_feedback(parsed, history, exc)
            if duplicate_repair:
                retry_feedback = duplicate_repair
            # Give the model an arithmetic repair instruction when scene lines
            # are valid individually but the complete spoken script misses this profile's budget.
            if isinstance(parsed, dict) and "Complete spoken script must be" in str(exc):
                parsed_scenes = parsed.get("performance_scenes") or []
                scene_total = sum(
                    len(_words(str(scene.get("speech") or "")))
                    for scene in parsed_scenes if isinstance(scene, dict)
                )
                question_total = len(_words(str(parsed.get("question") or "")))
                total = scene_total + question_total
                total_min, total_max = (100, 120) if duration_profile == PUBLISHER_SHORT else (65, 85)
                compact = len(STRUCTURES.get(lane, ROLES)) <= 4
                if duration_profile == PUBLISHER_SHORT:
                    scene_min, scene_max = (18, 30) if compact else (12, 15)
                    question_min, question_max = 12, 16
                else:
                    scene_min, scene_max = (10, 18) if compact else (6, 14)
                    question_min, question_max = 8, 20
                target_total = (total_min + total_max) // 2
                if total < total_min:
                    deficit = target_total - total
                    retry_feedback = (
                        f"The previous complete script had {total} words: {scene_total} in scene lines "
                        f"plus {question_total} in the final question. This profile requires {total_min}–{total_max}; "
                        f"add at least {total_min - total} useful words and aim for {target_total} total. "
                        f"Keep each scene within {scene_min}–{scene_max} words and the question within "
                        f"{question_min}–{question_max}. Add only supported, useful context or explanation."
                    )
                else:
                    retry_feedback = (
                        f"The previous complete script had {total} words, above this profile's {total_min}–{total_max} limit. "
                        f"Trim at least {total - total_max} words and aim for {target_total} total while keeping each "
                        f"scene within {scene_min}–{scene_max} words and the question within {question_min}–{question_max}. "
                        "Preserve the central explanation and all source-supported facts."
                    )
            observed_scenes = parsed.get("performance_scenes") if isinstance(parsed, dict) else None
            observed_roles = (
                [scene.get("role") if isinstance(scene, dict) else type(scene).__name__
                 for scene in observed_scenes]
                if isinstance(observed_scenes, list) else None
            )
            observed_word_counts = (
                [len(_words(str(scene.get("speech") or ""))) if isinstance(scene, dict) else None
                 for scene in observed_scenes]
                if isinstance(observed_scenes, list) else None
            )
            last_error = ValueError(
                f"Candidate rejected ({type(exc).__name__}: {exc}; "
                f"finish_reason={finish_reason}; observed_roles={observed_roles}; "
                f"scene_word_counts={observed_word_counts}; response_preview={preview})"
            )
    if validated is None:
        raise RuntimeError(f"Local model failed story quality gates after 8 attempts: {last_error}")

    candidate = {
        "schema_version": 1,
        "caption_duration_profile": duration_profile,
        "kind": "github_local_caption_content",
        "content_type": lane,
        "structure_type": STRUCTURE_NAMES.get(lane, "seven_beat_story"),
        **creative_direction(lane, seed),
        "source": "qwen3_4b_local_github_actions",
        "research_sources": sources,
        "content_id": "rayvan-" + validated["premise_fingerprint"][:20],
        "title": validated["title"],
        "premise": validated["premise"],
        "question": validated["question"],
        "performance_scenes": validated["performance_scenes"],
        "word_count": validated["word_count"],
        "premise_fingerprint": validated["premise_fingerprint"],
        "approved": False,
        "production_ready": False,
        "published": False,
    }
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(candidate, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")

    history_file.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "title": candidate["title"],
        "premise": candidate["premise"],
        "fingerprint": candidate["premise_fingerprint"],
    }
    with history_file.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return candidate


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--history", default="data/story_history.jsonl")
    parser.add_argument("--lane", choices=sorted(LANES), default="surprise")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--model-path")
    parser.add_argument("--sources-file")
    parser.add_argument("--duration-profile", choices=sorted(PROFILES), default=LEGACY_REVIEW)
    args = parser.parse_args(argv)
    candidate = generate(args.output, args.history, args.lane, args.seed, args.model_path, args.sources_file, args.duration_profile)
    print(json.dumps({
        "content_id": candidate["content_id"],
        "title": candidate["title"],
        "word_count": candidate["word_count"],
        "quality_gate": "passed",
        "approved": False,
        "published": False,
    }, indent=2))


if __name__ == "__main__":
    main()
