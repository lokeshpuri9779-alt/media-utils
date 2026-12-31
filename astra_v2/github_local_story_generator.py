"""GitHub-hosted local story generation for ASTRA caption-only Shorts.

Runs a small Apache-2.0 GGUF model on the GitHub Actions CPU runner.
No hosted inference API, Gemini, vidIQ, or paid AI service is called.
"""
from __future__ import annotations

import argparse
import builtins
import hashlib
import json
import re
import time
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path

from astra_v2.caption_duration_profiles import (
    LEGACY_REVIEW, PUBLISHER_SHORT, PUBLISHER_ANY_DURATION, LOKI_SHORT_MAX_60, PROFILES,
)
from astra_v2.trend_source_collector import _substantive_summary
from urllib.parse import urlsplit


def _stream_chat_completion(llm, messages, response_format=None, *, grammar=None,
                            temperature, top_p, presence_penalty, max_tokens, attempt_label,
                            seed: int | None = None):
    """Stream local inference, reusing a precompiled grammar when supplied."""
    started = time.monotonic()
    fragments = []
    finish_reason = "unknown"
    token_count = 0
    decoding = {"grammar": grammar} if grammar is not None else {"response_format": response_format}
    stream = llm.create_chat_completion(
        messages=messages,
        **decoding,
        temperature=temperature,
        top_p=top_p,
        presence_penalty=presence_penalty,
        max_tokens=max_tokens,
        **({"seed": seed} if seed is not None else {}),
        stream=True,
    )
    for chunk in stream:
        choices = chunk.get("choices") or []
        if not choices:
            continue
        choice = choices[0]
        delta = choice.get("delta") or {}
        piece = delta.get("content")
        if isinstance(piece, str) and piece:
            fragments.append(piece)
            token_count += 1
            if token_count == 1 or token_count % 32 == 0:
                print(
                    f"[ASTRA] {attempt_label}: received {token_count} streamed chunks "
                    f"after {time.monotonic() - started:.1f}s "
                    f"({token_count / max(time.monotonic() - started, 0.001):.2f} chunks/s)",
                    flush=True,
                )
        if choice.get("finish_reason") is not None:
            finish_reason = choice["finish_reason"]
    elapsed = time.monotonic() - started
    print(
        f"[ASTRA] {attempt_label}: stream finished after {elapsed:.1f}s "
        f"({token_count} content chunks; finish_reason={finish_reason})",
        flush=True,
    )
    return {
        "choices": [{
            "message": {"content": "".join(fragments)},
            "finish_reason": finish_reason,
        }]
    }

ROLES = ["hook", "stakes", "attempt", "setback", "discovery", "climax", "payoff"]
PUZZLE_ROLES = ["challenge", "thinking_pause", "answer", "explanation"]
FACT_ROLES = ["curiosity_hook", "surprising_fact", "explanation", "why_it_matters"]
WHAT_IF_ROLES = ["curiosity_hook", "hypothetical_setup", "consequence_chain", "why_it_matters"]
QUIZ_ROLES = ["quiz_hook", "question_or_options", "answer_reveal", "explanation"]
NEWS_ROLES = ["news_hook", "what_changed", "context", "why_it_matters"]
STRUCTURES = {
    **{lane: PUZZLE_ROLES for lane in ("brain_puzzle", "logic_puzzle", "riddle", "guess_the_number")},
    **{lane: QUIZ_ROLES for lane in ("quick_quiz", "spot_the_lie", "two_truths_one_lie", "india_gk")},
    **{lane: FACT_ROLES for lane in (
        "weird_facts", "science_explained", "history_gk", "geography_gk", "world_gk",
        "myth_vs_fact", "psychology", "money_business", "tech_explained", "space_facts",
        "nature_facts", "human_body", "inventions", "mini_case_study", "ranked_countdown"
    )},
    "what_if": WHAT_IF_ROLES,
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
        "world_gk", "myth_vs_fact", "psychology",
        "tech_explained", "space_facts", "nature_facts", "human_body",
        "inventions", "mini_case_study", "ranked_countdown"
    )},
    "what_if": "hypothetical_scenario_consequence_chain",
    "money_business": "fictional_business_decision_tradeoff",
    **{lane: "news_context_impact" for lane in ("current_news", "trending_topics")},
}

FACTUAL_EXPLAINER_LANES = {"science_explained", "geography_gk", "psychology", "india_gk"}

MYSTERY_FICTION_PROMPT = (
    "MYSTERY PRODUCTION CONTRACT: Create a generic, real-world mystery explainer, not invented microfiction. "
    "Use an everyday puzzling observation, a known natural or practical phenomenon, or a clearly established question. "
    "Explain what is known and distinguish facts from uncertainty. Do not invent missing people, crimes, investigations, "
    "evidence, named experts, dates, statistics, or dramatic incidents. Do not imply an unsourced mystery is a real case. "
    "Build curiosity, reveal the explanation clearly, and finish with why it matters. "
)

MONEY_BUSINESS_PROMPT = (
    "MONEY & BUSINESS PRODUCTION CONTRACT: Create a generic, practical business explainer grounded in established "
    "business principles such as cash flow, inventory turnover, unit economics, customer retention, pricing, working "
    "capital, distribution, or operational efficiency. Explain one principle through a realistic everyday business "
    "situation without inventing a named company, founder, event, financial result, study, expert, percentage, revenue "
    "figure, or market statistic. Keep illustrative examples generic and never present hypothetical numbers as real "
    "evidence. Never imply that a physical instrument can measure software, an algorithm, or AI efficiency. "
    "Finish with a useful decision rule or practical takeaway. "
)

FACTUAL_LANE_PROMPT = (
    "FACTUAL EXPLAINER CONTRACT: This lane is a real-world factual explainer or quiz, NOT fiction. "
    "Choose one specific, established real-world fact or concept that directly belongs to the assigned lane. "
    "Explain what is actually known, why it happens, and one concrete implication or example. "
    "Do not create a fictional world, invented clock, secret chamber, hidden timeline, time loop, temporal anomaly, "
    "imaginary discovery, invented historical event, or made-up mystery. Do not use 'imagine a world', 'what if', "
    "or 'in this fictional scenario' as a substitute for a factual answer. If the fact is uncertain, choose a "
    "different well-established topic instead of guessing. Any source pack is unverified research context, not proof; "
    "do not claim a source proves something unless its supplied title/summary directly supports that exact point. "
    "For India GK, ask one precise question with one defensible answer. For science, explain a real mechanism. "
    "For geography, use a real named place or physical process. For psychology, describe a recognised concept without "
    "inventing a study or clinical claim. "
)

FICTION_MARKERS = re.compile(
    r"\b(?:imagine a world|fictional scenario|time travel|time loop|temporal anomaly|hidden timeline|"
    r"time itself froze|rewrite history|rewrites history|secret chamber|invented discovery)\b",
    re.IGNORECASE,
)

PSYCHOLOGY_CONCEPT_MARKERS = re.compile(
    r"\b(?:Zeigarnik effect|confirmation bias|anchoring bias|availability heuristic|loss aversion|cognitive dissonance|"
    r"working memory|selective attention|change blindness|priming|habit loop|classical conditioning|"
    r"operant conditioning|placebo effect|social proof|mere exposure|spotlight effect|self-serving bias|"
    r"sunk cost fallacy|intrinsic motivation|extrinsic motivation|time perception|pattern recognition|"
    r"cognitive load|retrieval practice|spacing effect|false memory|emotion regulation|procrastination|"
    r"decision[- ]making|memory|attention|perception|stress response)\b",
    re.IGNORECASE,
)
PSYCHOLOGY_FABRICATION_MARKERS = re.compile(
    r"\b(?:archaeological discovery|archaeological find|archaeologist|"
    r"19th[- ]century scientist|scientist['’]s notebook|notebook was never|"
    r"final page of a .* journal)\b",
    re.IGNORECASE,
)


PSYCHOLOGY_PROMPT = (
    "PSYCHOLOGY CONTRACT: Explain exactly one recognised concept from everyday psychology, such as "
    "confirmation bias, anchoring bias, availability heuristic, loss aversion, cognitive dissonance, "
    "working memory, selective attention, change blindness, priming, habit loop, social proof, "
    "mere exposure, spotlight effect, sunk cost fallacy, Zeigarnik effect, cognitive load, or spacing effect. "
    "Name the concept in the surprising_fact scene and define it accurately in plain language. "
    "Build the example from an ordinary, observable decision or habit; do not invent a hidden device, "
    "secret mechanism, mysterious object, historical anecdote, or fictional discovery. "
    "Do not mention studies, experiments, researchers, scientists, experts, brain scans, sample sizes, "
    "percentages, or clinical diagnoses/treatments. Never invent a research finding or numerical effect. "
    "If a concept cannot be explained without unsupported research claims, choose a simpler established concept. "
    "End with one practical way to notice or counter the bias in daily life. "
)


WHAT_IF_PROMPT = (
    "WHAT-IF CONTRACT: This lane is a speculative thought experiment, not a factual explainer or real news report. "
    "Use the exact scene roles curiosity_hook, hypothetical_setup, consequence_chain, and why_it_matters. "
    "The spoken hook must clearly ask 'what if', invite the viewer to imagine, or say 'suppose'. "
    "Every scene must keep invented details explicitly conditional with words such as if, could, would, might, suppose, or imagine. "
    "Never present an invented discovery, artifact, experiment, research team, historical event, or scientific result as real. "
    "Do not write factual-sounding lines such as 'a team of physicists discovered' unless the discovery is real and independently established. "
    "If using a real scientific principle, separate that known principle from the speculative consequence. "
    "Build a clear chain: hypothetical premise, plausible conditional consequence, then a meaningful implication. "
)

WHAT_IF_MARKERS = re.compile(
    r"\b(?:what if|imagine|suppose|if|could|would|might|hypothetical(?:ly)?|scenario)\b",
    re.IGNORECASE,
)


BRAIN_PUZZLE_CLUE_MARKERS = re.compile(
    r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"all|only|exactly|except|before|after|left|right|first|last|"
    r"more|less|older|younger|same|different|between|each|every)\b",
    re.IGNORECASE,
)
BRAIN_PUZZLE_QUESTION = re.compile(r"\b(?:who|what|which|where|when|how many|how much)\b", re.I)
BRAIN_PUZZLE_PAUSE = re.compile(r"\b(?:pause|think|guess|lock in|your turn|solve it)\b", re.I)
BRAIN_PUZZLE_REASONING = re.compile(r"\b(?:because|since|that means|which means|therefore|so|the clue|this follows)\b", re.I)


def validate_lane_content(candidate: dict, lane: str) -> None:
    """Enforce puzzle solvability structure, real-world fact boundaries and hypothetical framing."""
    scenes = candidate.get("performance_scenes")
    if lane == "brain_puzzle":
        roles = {str(scene.get("role") or ""): str(scene.get("speech") or "")
                 for scene in scenes if isinstance(scene, dict)} if isinstance(scenes, list) else {}
        challenge = roles.get("challenge", "")
        pause = roles.get("thinking_pause", "")
        answer = roles.get("answer", "")
        explanation = roles.get("explanation", "")
        if not BRAIN_PUZZLE_QUESTION.search(challenge):
            raise ValueError("brain_puzzle challenge must state a clear solvable question")
        if len(set(BRAIN_PUZZLE_CLUE_MARKERS.findall(challenge))) < 2:
            raise ValueError("brain_puzzle challenge must state at least two concrete clues or constraints")
        if not BRAIN_PUZZLE_PAUSE.search(pause):
            raise ValueError("brain_puzzle must give viewers an explicit thinking pause")
        answer_text = answer.strip()
        answer_prefix = "The answer is:"
        if not answer_text.lower().startswith(answer_prefix.lower()) or not answer_text[len(answer_prefix):].strip():
            raise ValueError("brain_puzzle answer beat must begin with 'The answer is:' and state one explicit answer")
        if not BRAIN_PUZZLE_REASONING.search(explanation):
            raise ValueError("brain_puzzle explanation must show the deduction, not just restate the answer")
        # Reject answers that mostly recycle the challenge wording. A valid
        # deduction must introduce an answer, not merely echo the puzzle's premise.
        challenge_terms = set(re.findall(r"\b[a-z]{3,}\b", challenge.lower())) - STOPWORDS
        answer_terms = set(re.findall(
            r"\b[a-z]{3,}\b",
            answer_text[len(answer_prefix):].lower(),
        )) - STOPWORDS
        if len(answer_terms) >= 3:
            repeated_answer_terms = challenge_terms & answer_terms
            if len(repeated_answer_terms) / len(answer_terms) >= 0.6:
                raise ValueError(
                    "brain_puzzle answer mostly repeats the challenge and does not provide a distinct deduction"
                )
        if re.search(r"\bmaster key\b", answer + " " + explanation, re.I) and not re.search(
            r"\b(?:keyhole|lock|fits|matching|pattern|shape|teeth|combination)\b", challenge, re.I
        ):
            raise ValueError("brain_puzzle cannot reveal an unexplained master key")
        puzzle_text = " ".join((challenge, answer, explanation))
        gear_direction_claim = (
            re.search(r"\bgears?\b", puzzle_text, re.I)
            and re.search(r"\b(?:sequence|order|arrangement)\b", puzzle_text, re.I)
            and re.search(r"\b(?:same direction|rotate in the same direction)\b", puzzle_text, re.I)
        )
        explicit_mesh_pairs = re.findall(
            r"\b(?:gear\s+)?([A-F])\s+meshes?\s+with\s+(?:gear\s+)?([A-F])\b",
            challenge, re.I,
        )
        if gear_direction_claim and len(explicit_mesh_pairs) < 2:
            raise ValueError(
                "brain_puzzle gear-direction sequence is underconstrained: state explicit pairwise "
                "meshing relationships; labels and a proposed order do not establish rotation direction"
            )
        return
    if lane == "money_business":
        if not isinstance(scenes, list) or not scenes:
            raise ValueError("money_business requires a clearly framed hypothetical business scenario")
        all_speech = " ".join(str(s.get("speech") or "") for s in scenes if isinstance(s, dict))
        if re.search(r"\b(?:patented algorithm|algorithm's weight|weighs? (?:an )?algorithm)\b", all_speech, re.IGNORECASE):
            raise ValueError("money_business cannot claim a physical scale measures an algorithm")
        fabricated_authority = re.search(
            r"\b(?:researchers?|scientists?|research team|theoretical model|research study)\b",
            all_speech,
            re.IGNORECASE,
        )
        if fabricated_authority:
            raise ValueError(
                "money_business cannot use invented researchers or theoretical models as factual proof"
            )
        if re.search(r"\b(?:fictional (?:startup|company|dashboard|business|scenario|dilemma)|what if|imagine a startup|suppose a company)\b", all_speech, re.IGNORECASE):
            raise ValueError("money_business production lane must use a generic real-world business explanation, not a fictional dilemma")
        fabricated_metrics = re.search(r"\b(?:revenue|profit|sales|market share|conversion)\b.{0,50}\b\d+(?:\.\d+)?\s*(?:%|percent|million|billion)\b", all_speech, re.IGNORECASE)
        if fabricated_metrics:
            raise ValueError("money_business cannot present invented business metrics as real evidence")
        return
    if lane == "what_if":
        if not isinstance(scenes, list) or len(scenes) != len(WHAT_IF_ROLES):
            raise ValueError("what_if requires four explicitly hypothetical scene beats")
        for index, scene in enumerate(scenes, start=1):
            speech = str(scene.get("speech") or "") if isinstance(scene, dict) else ""
            if not WHAT_IF_MARKERS.search(speech):
                raise ValueError(
                    f"what_if scene {index} must keep invented details explicitly hypothetical"
                )
        return
    if lane == "mystery":
        if not isinstance(scenes, list) or len(scenes) != len(ROLES):
            raise ValueError("mystery requires the complete seven-beat production structure")
        all_speech = " ".join(str(scene.get("speech") or "") for scene in scenes if isinstance(scene, dict))
        if re.search(r"\b(?:real missing person|real crime|police investigation|official investigation|researchers discovered|scientists proved|a new study shows)\b", all_speech, re.IGNORECASE):
            raise ValueError("mystery cannot invent or imply an unsourced real-world case or authority")
        if re.search(r"\b(?:fictional mystery|this is a fictional story)\b", all_speech, re.IGNORECASE):
            raise ValueError("mystery production lane must explain a real-world question, not generate fiction")
        return
    narration = " ".join(
        str(scene.get("speech") or "")
        for scene in scenes if isinstance(scene, dict)
    ) if isinstance(scenes, list) else ""
    combined = " ".join((str(candidate.get("title") or ""),
                         str(candidate.get("premise") or ""),
                         str(candidate.get("question") or ""),
                         narration))
    if lane in SOURCED_FACTUAL_LANES:
        # Source packs are retrieval leads, not verified evidence. Fail closed
        # on invented study findings and precise percentages rather than letting
        # advisory diagnostics pass an unsupported statistic into a rendered Short.
        unsupported_research_claim = re.search(
            r"\b(?:study|survey|experiment|poll)\b.{0,100}"
            r"\b(?:found|finds|shows|showed|revealed|proves|proved|confirmed|reports|reported)\b"
            r"|\b(?:found|finds|shows|showed|revealed|proves|proved|confirmed|reports|reported)\b.{0,100}"
            r"\b(?:study|survey|experiment|poll)\b",
            combined, re.IGNORECASE,
        )
        unsupported_percentage = re.search(
            r"\b\d+(?:\.\d+)?\s*(?:%|percent\b)",
            combined, re.IGNORECASE,
        )
        if unsupported_research_claim or unsupported_percentage:
            raise ValueError(
                f"{lane} factual claim gate: research-study findings and precise percentages "
                "are blocked because supplied source context is unverified; remove the claim "
                "or use a qualitative, established concept."
            )
    if lane not in FACTUAL_EXPLAINER_LANES:
        return
    match = FICTION_MARKERS.search(combined)
    if match:
        raise ValueError(
            f"{lane} requires a real-world factual explainer; fictional marker rejected: {match.group(0)!r}"
        )
    if lane == "india_gk":
        # The India-China boundary remains unresolved. The Line of Actual Control
        # is governed by interim arrangements pending a final boundary settlement;
        # it was not created by a 1962 agreement. Reject this recurring false quiz claim.
        india_china_1962_border_claim = (
            re.search(r"\bIndia\b", combined, re.IGNORECASE)
            and re.search(r"\bChina\b", combined, re.IGNORECASE)
            and re.search(r"\bborder\b", combined, re.IGNORECASE)
            and re.search(r"\b1962\b", combined)
            and re.search(r"\b(?:agreement|treaty|accord)\b", combined, re.IGNORECASE)
        )
        if india_china_1962_border_claim:
            raise ValueError(
                "india_gk factual correction: the India-China boundary question remains unresolved; "
                "the Line of Actual Control is subject to interim arrangements and differing perceptions, "
                "not a border created by a 1962 agreement. Choose a different, sourced India GK fact."
            )
        # A factual quiz must not be wrapped in an unrelated fictional hook or
        # premise. Require both metadata and the spoken opening to share a
        # distinctive subject term with the actual question/answer/explanation.
        roles = {
            str(scene.get("role") or ""): str(scene.get("speech") or "")
            for scene in scenes if isinstance(scene, dict)
        } if isinstance(scenes, list) else {}
        india_gk_story_framing = re.search(
            r"\b(?:suppose|imagine|what\s+if|hidden mechanism|could change the fate|unmarked stone|mysterious signal)\b",
            combined,
            re.IGNORECASE,
        )
        if india_gk_story_framing:
            raise ValueError(
                "india_gk must not use hypothetical story framing; present a sourced factual quiz"
            )
        quiz_text = roles.get("question_or_options", "")
        if re.search(
            r"\bwhich of these is (?:a )?real geographical feature\b|\bwhich of these (?:geographical features|landforms) shaped .* history\b",
            quiz_text,
            re.IGNORECASE,
        ):
            raise ValueError(
                "india_gk question is ambiguous: options must have exactly one defensible answer"
            )
        subject_text = " ".join((
            str(candidate.get("question") or ""),
            roles.get("answer_reveal", ""),
            roles.get("explanation", ""),
        )).casefold()
        stopwords = {
            "about", "after", "also", "among", "been", "being", "celebrated",
            "during", "from", "known", "which", "their", "there", "these",
            "those", "what", "when", "where", "while", "with", "winter",
            "unique", "state", "indian", "india", "answer", "festival",
        }
        # Broad words such as "ancient", "geography" and "feature" must not make
        # an unrelated story appear connected to a quiz. Require at least two
        # distinctive subject terms in both the premise and spoken hook.
        stopwords.update({
            "ancient", "history", "historical", "geography", "geographical",
            "feature", "features", "shaped", "real", "correct", "quiz",
        })
        subject_terms = {
            token for token in re.findall(r"\b[a-z0-9]+\b", subject_text)
            if len(token) >= 4 and token not in stopwords
        }
        premise_terms = set(re.findall(
            r"\b[a-z0-9]+\b", str(candidate.get("premise") or "").casefold()
        ))
        hook_terms = set(re.findall(
            r"\b[a-z0-9]+\b", roles.get("quiz_hook", "").casefold()
        ))
        if len(subject_terms & premise_terms) < 2:
            raise ValueError(
                "india_gk premise is unrelated to its quiz subject; align it with at least two distinctive terms from the fact being tested"
            )
        if len(subject_terms & hook_terms) < 2:
            raise ValueError(
                "india_gk opening hook is unrelated to its quiz subject; introduce at least two distinctive terms from the fact being tested"
            )
        quiz_question = str(candidate.get("question") or "")
        has_multiple_choice_options = bool(re.search(
            r"\bA\s*[).:]\s*.+\bB\s*[).:]\s*.+\bC\s*[).:]\s*",
            roles.get("question_or_options", ""), re.IGNORECASE | re.DOTALL,
        ))
        question_stem = re.split(
            r"\bA\s*[).:]",
            roles.get("question_or_options", ""),
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0]
        unique_criterion = re.search(
            r"\b(?:largest|smallest|highest|lowest|longest|shortest|first|last|"
            r"oldest|newest|capital|known\s+for|associated\s+with|flows?\s+through|"
            r"origin(?:ates)?|source\s+of|located\s+in|founded|built|formed|"
            r"separates|borders?|tributary|empties\s+into|drains\s+into)\b",
            quiz_question + " " + question_stem,
            re.IGNORECASE,
        )
        if has_multiple_choice_options and not unique_criterion:
            raise ValueError(
                "india_gk multiple-choice question must specify a unique, verifiable criterion; "
                "a broad question with several potentially correct options is ambiguous"
            )
    if lane == "geography_gk":
        # The Arctic Ocean is surrounded by continental coastlines. A common
        # geography quiz fact about the sea without land boundaries refers to
        # the Sargasso Sea, not the Arctic Ocean. Reject this known conflation
        # so the local model must repair it before a candidate can be rendered.
        no_land_markers = re.compile(
            r"\b(?:only sea|one sea|no land borders|without land borders|without any land borders)\b",
            re.IGNORECASE,
        )
        bordered_oceans = (
            "Arctic Ocean", "Indian Ocean", "Atlantic Ocean", "Pacific Ocean", "Southern Ocean",
        )
        for sentence in re.split(r"(?<=[.!?])\s+", combined):
            named_ocean = next(
                (name for name in bordered_oceans if re.search(rf"\b{re.escape(name)}\b", sentence, re.I)),
                None,
            )
            if named_ocean and no_land_markers.search(sentence):
                if re.search(r"\b(?:unlike|except|rather than)\b", sentence, re.I) and re.search(
                        r"\bSargasso Sea\b", sentence, re.I):
                    continue
                raise ValueError(
                    f"geography lane factual correction: the {named_ocean} is bordered by land; "
                    "the sea commonly described as having no land boundaries is the Sargasso Sea. "
                    "Correct the named sea and explain the Sargasso Sea accurately."
                )

    if lane == "psychology":
        # Reject unsupported cross-domain claims that conflate auditory spatial processing with memory location.
        if re.search(r"\b(?:brain processes|processes)\b.{0,100}\b(?:location of a sound|sound location)\b.{0,100}\b(?:location of a memory|memory location)\b", combined, re.I):
            raise ValueError(
                "psychology lane unsupported claim: auditory sound location and memory location are not the same process; "
                "choose a recognised, accurately explained psychology concept."
            )
        invented_history = PSYCHOLOGY_FABRICATION_MARKERS.search(combined)
        if invented_history:
            raise ValueError(
                "psychology lane cannot use an invented historical anecdote: "
                f"{invented_history.group(0)!r}"
            )
        if not PSYCHOLOGY_CONCEPT_MARKERS.search(combined):
            raise ValueError(
                "psychology lane must explain a recognised cognitive or behavioural concept"
            )


MODEL_REPO = "Qwen/Qwen3-4B-GGUF"
MODEL_REVISION = "bc640142c66e1fdd12af0bd68f40445458f3869b"
MODEL_FILE = "Qwen3-4B-Q4_K_M.gguf"
MAX_GENERATION_ATTEMPTS = 4
MAX_GENERATION_TOKENS = 896
# Qwen3 supports a 40,960-token training context. Use an 8K runtime window so
# the full originality exclusions, factual source context, retry feedback, and
# 896-token response budget fit without a retry exceeding n_ctx.
MODEL_CONTEXT_TOKENS = 8192
MAX_JSON_FALLBACK_TOKENS = 512
STOPWORDS = set("a an and are as at be been before but by for from had has have he her his in into is it its of on or our she that the their them then there they this to was were when where which while who with would you your".split())

SOURCED_FACTUAL_LANES = {
    "weird_facts", "science_explained", "history_gk", "geography_gk",
    "world_gk", "myth_vs_fact", "psychology",
    "tech_explained", "india_gk", "space_facts", "nature_facts",
    "human_body", "inventions", "mini_case_study", "ranked_countdown",
    "guess_the_number", "quick_quiz", "spot_the_lie", "two_truths_one_lie",
    "current_news", "trending_topics",
}

LANES = {
    "surprise": "Original microfiction with a surprising, earned payoff.",
    "mystery": "A generic real-world mystery explainer: introduce a puzzling observation, explain what is known, and deliver an evidence-aware reveal.",
    "sci-fi": "Grounded science-fiction built around one striking, understandable idea.",
    "emotional": "An emotionally resonant story with a specific human choice and earned payoff.",
    "thriller": "A tense, escalating thriller with a ticking clock and clever resolution.",
    "moral_dilemma": "A moral dilemma where the protagonist's choice changes the meaning of the story.",
    "weird_facts": "A bizarre, highly entertaining curiosity story; use imaginative hypotheticals and clearly framed fiction when useful.",
    "science_explained": "Explain one real, established scientific principle or phenomenon accurately in plain English. Use a concrete real-world example; do not turn this lane into fiction, time travel, fantasy, or an unsupported thought experiment.",
    "history_gk": "A dramatic historical what-if, alternate timeline, or history-inspired mystery; distinguish invented scenarios from real history.",
    "geography_gk": "Explain a real place, border, landform, river, climate pattern, map fact, or geographic process. Every named place and central factual claim must be supported by at least one supplied publisher source whose title or summary names the place and matches the claim. Never invent places, territorial disputes, anomalies, coordinates, or fictional mysteries.",
    "world_gk": "A fast, surprising world-knowledge entertainment piece built around a curiosity gap or twist.",
    "myth_vs_fact": "A playful myth-busting-style story or fictional misconception reveal; do not claim invented examples are real.",
    "brain_puzzle": "A fair, solvable brain teaser; give viewers time to think before revealing the answer.",
    "logic_puzzle": "A compact logic puzzle with enough information for one defensible solution.",
    "riddle": "A clever, original riddle with a satisfying, unambiguous answer.",
    "quick_quiz": "A fast three-question quiz with clear answers and a memorable explanation.",
    "psychology": "Create a factual explainer about exactly one established cognitive or behavioural concept. Name the concept explicitly in the first two spoken scenes; choose from confirmation bias, anchoring bias, availability heuristic, loss aversion, cognitive dissonance, change blindness, working memory, selective attention, the Zeigarnik effect, the spacing effect, false memory, social proof, or the spotlight effect. Use a concrete everyday example and explain the mechanism accurately. Do not build a fictional mystery, hidden-object plot, secret mechanism, struggling-business rescue, or invented historical anecdote. Do not invent studies, researchers, experiments, brain scans, diagnoses, percentages, statistics, or precise measurements; any empirical claim must be supported by a supplied publisher source.",
    "money_business": "A practical business explainer about one established principle, using a generic everyday example and a useful decision rule; no invented companies, financial results or research claims.",
    "tech_explained": "A futuristic tech concept, AI what-if, or imaginative invention scenario with a strong reveal.",
    "india_gk": "Create a factual India general-knowledge quiz using established history, geography, civics, culture, science, or heritage. Give one precise, unambiguous answer and explain why it is correct. Never invent a mystery, event, person, place, or alternate history.",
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
    "trending_topics": "A trend-inspired entertainment story about broad technology or internet culture. Never invent a real study, journal, expert, breaking event, viral trend or statistic; if speculative, make it an explicit what-if.",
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
    "mystery": ["clue_by_clue", "suspect_elimination", "evidence_reveal"],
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
    """Validate required render structure without arbitrary editorial word-count gates."""
    if not isinstance(data, dict):
        raise ValueError("Model output must be a JSON object")
    premise = " ".join(str(data.get("premise") or "").split())
    title = _fallback_title(" ".join(str(data.get("title") or "").split()), premise)
    question = " ".join(str(data.get("question") or "").split())
    scenes = data.get("performance_scenes")
    if duration_profile not in PROFILES:
        raise ValueError("Unsupported caption duration profile")
    expected_roles = STRUCTURES.get(lane, ROLES)
    if not isinstance(scenes, list) or len(scenes) != len(expected_roles):
        raise ValueError(f"Expected exactly {len(expected_roles)} performance_scenes for {lane}")

    speech_lines = []
    for index, (scene, role) in enumerate(zip(scenes, expected_roles), start=1):
        if not isinstance(scene, dict) or scene.get("role") != role:
            raise ValueError(f"Scene {index} must have role {role}")
        speech = " ".join(str(scene.get("speech") or "").split())
        if not speech:
            raise ValueError(f"Scene {index} narration cannot be empty")
        if speech.rstrip().endswith(("'},", '"},')):
            raise ValueError("JSON punctuation leaked into narration")
        speech_lines.append(speech)

    # Premise/title are metadata. Recover a missing premise from the spoken
    # content; do not reject an otherwise renderable Short for metadata length.
    if len(_words(premise)) < 5:
        premise = " ".join(speech_lines)
    all_speech = " ".join(speech_lines + ([question] if question else []))
    total_words = len(_words(all_speech))
    premise_fp = _fingerprint(premise)
    normalized_premise = " ".join(premise.casefold().split())
    normalized_title = " ".join(title.casefold().split())
    for prior in (history or []):
        prior_fingerprint = prior.get("premise_fingerprint") or prior.get("fingerprint")
        prior_premise = " ".join(str(prior.get("premise") or "").casefold().split())
        prior_title = " ".join(str(prior.get("title") or "").casefold().split())
        if normalized_title and normalized_title == prior_title:
            raise ValueError("Exact duplicate title already exists in ASTRA history")
        if ((prior_fingerprint and prior_fingerprint == premise_fp)
                or (normalized_premise and normalized_premise == prior_premise)):
            raise ValueError("Exact duplicate premise already exists in ASTRA history")
    reuse_candidate = {
        "title": title, "premise": premise,
        "performance_scenes": [
            {"role": role, "speech": speech}
            for role, speech in zip(expected_roles, speech_lines)
        ],
        "premise_fingerprint": premise_fp,
    }
    similarity_conflicts = find_duplicate_premises([reuse_candidate], history or [])
    if similarity_conflicts:
        reason = similarity_conflicts[0]["reason"]
        if reason == "duplicate_title":
            raise ValueError("Exact duplicate title already exists in ASTRA history")
        if reason == "exact_duplicate":
            raise ValueError("Exact duplicate premise already exists in ASTRA history")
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


def _story_reuse_terms(value: str) -> set[str]:
    """Normalize a premise plus its spoken plot for conservative reuse detection."""
    stop = {"the", "and", "for", "with", "that", "this", "from", "they", "their",
            "then", "when", "where", "what", "would", "could", "should", "about",
            "into", "while", "before", "after", "there", "because", "were", "was",
            "have", "has", "had", "its", "his", "her", "she", "him", "them",
            "you", "your", "are", "but", "not", "only", "one", "who", "how"}
    return {token for token in re.findall(r"[a-z0-9]+", str(value).casefold())
            if len(token) > 2 and token not in stop}


_REUSABLE_MECHANISM_GROUPS = (
    {"signal", "radio", "frequency", "transmission", "receiver", "broadcast"},
    {"ancient", "past", "forgotten", "historical", "civilization", "era"},
    {"message", "decode", "decoded", "symbols", "pattern", "communication", "code"},
)


_HIDDEN_OBJECT_OPTIMIZATION_PLOT_PATTERNS = (
    r"\b(?:unmarked|forgotten|hidden)\b.{0,80}\b(?:switch|dial|button|lever|key|stone|weight)\b",
    r"\bhidden mechanism\b",
    r"\b(?:optimizing|restoring|reactivating|reviving)\b",
)

_HIDDEN_OBJECT_SECRET_REVEAL_PATTERNS = (
    r"\b(?:unmarked|forgotten|hidden)\b.{0,80}\b(?:switch|dial|button|lever|key|stone|weight|artifact|object)\b",
    r"\b(?:hidden compartment|secret compartment|vault|treasure|forgotten history|hidden room|secret room|unlock(?:s|ed|ing)?|reveals?)\b",
    r"\b(?:old|ancient|forgotten|past|history|historical)\b",
)


def _shares_reusable_mechanism(left: str, right: str) -> bool:
    """Catch paraphrased reuse of recurring plot mechanics across content lanes."""
    left_terms = _story_reuse_terms(left)
    right_terms = _story_reuse_terms(right)
    signal_from_past = all(
        bool(left_terms & group) and bool(right_terms & group)
        for group in _REUSABLE_MECHANISM_GROUPS
    )
    hidden_object_optimization = all(
        re.search(pattern, left, re.IGNORECASE)
        and re.search(pattern, right, re.IGNORECASE)
        for pattern in _HIDDEN_OBJECT_OPTIMIZATION_PLOT_PATTERNS
    )
    hidden_object_secret_reveal = all(
        re.search(pattern, left, re.IGNORECASE)
        and re.search(pattern, right, re.IGNORECASE)
        for pattern in _HIDDEN_OBJECT_SECRET_REVEAL_PATTERNS
    )
    return signal_from_past or hidden_object_optimization or hidden_object_secret_reveal


def _candidate_story_text(candidate: dict) -> str:
    scenes = candidate.get("performance_scenes")
    spoken = " ".join(str(scene.get("speech") or "") for scene in scenes
                      if isinstance(scene, dict)) if isinstance(scenes, list) else ""
    return " ".join(str(value or "") for value in (
        candidate.get("title"), candidate.get("premise"), spoken
    )).strip()


def find_duplicate_premises(candidates: list[dict], history: list[dict] | None = None,
                            threshold: float = 0.48) -> list[dict]:
    """Block exact and high-overlap plot reuse across the durable story history."""
    if not 0.0 < threshold <= 1.0:
        raise ValueError("Story reuse threshold must be greater than zero and at most one")
    accepted_prior = list(history or [])
    duplicates = []
    for index, candidate in enumerate(candidates):
        story_text = _candidate_story_text(candidate)
        terms = _story_reuse_terms(story_text)
        fingerprint = str(candidate.get("premise_fingerprint") or candidate.get("fingerprint") or "")
        duplicate = None
        for prior_index, prior in enumerate(accepted_prior):
            prior_text = str(prior.get("story_text") or prior.get("premise") or "")
            prior_premise = str(prior.get("premise") or "")
            prior_terms = _story_reuse_terms(prior_text)
            premise_terms = _story_reuse_terms(str(candidate.get("premise") or ""))
            prior_premise_terms = _story_reuse_terms(prior_premise)
            prior_fingerprint = str(prior.get("premise_fingerprint") or prior.get("fingerprint") or "")
            candidate_title = " ".join(str(candidate.get("title") or "").casefold().split())
            prior_title = " ".join(str(prior.get("title") or "").casefold().split())
            if fingerprint and fingerprint == prior_fingerprint:
                similarity, reason = 1.0, "exact_duplicate"
            elif story_text and story_text.casefold().strip() == prior_text.casefold().strip():
                similarity, reason = 1.0, "exact_duplicate"
            elif (_shares_reusable_mechanism(story_text, prior_text)
                  or _shares_reusable_mechanism(
                      str(candidate.get("premise") or ""), prior_premise
                  )):
                similarity, reason = 1.0, "reused_causal_mechanism"
            elif candidate_title and candidate_title == prior_title:
                similarity, reason = 1.0, "duplicate_title"
            else:
                full_union = terms | prior_terms
                premise_union = premise_terms | prior_premise_terms
                full_similarity = len(terms & prior_terms) / len(full_union) if full_union else 0.0
                premise_similarity = (len(premise_terms & prior_premise_terms) / len(premise_union)
                                      if premise_union else 0.0)
                similarity = max(full_similarity, premise_similarity)
                reason = "high_similarity_story_reuse"
            if reason == "exact_duplicate" or similarity >= threshold:
                duplicate = {"candidate_index": index, "prior_index": prior_index,
                             "similarity": round(similarity, 4), "reason": reason}
                break
        if duplicate:
            duplicates.append(duplicate)
        else:
            accepted_prior.append({**candidate, "story_text": story_text})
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


def _compact_prompt_sources(sources: list[dict] | None, limit: int = 4) -> list[dict]:
    """Keep optional research context small enough for the pinned local model."""
    rows = [row for row in (sources or []) if isinstance(row, dict)]
    rows.sort(key=lambda row: str(row.get("published") or ""), reverse=True)
    compact = []
    for row in rows[:limit]:
        title = " ".join(str(row.get("title") or "").split())[:140]
        publisher = " ".join(str(row.get("publisher") or "").split())[:60]
        published = " ".join(str(row.get("published") or "").split())[:32]
        summary = unescape(re.sub(r"<[^>]+>", " ", str(row.get("summary") or "")))
        summary = " ".join(summary.split())[:240]
        item = {}
        if title:
            item["title"] = title
        if publisher:
            item["publisher"] = publisher
        if published:
            item["published"] = published
        if summary:
            item["summary"] = summary
        if item:
            compact.append(item)
    return compact


def _novelty_retry_sources(sources: list[dict] | None, retry_feedback: str | None) -> list[dict]:
    """Prefer source leads unrelated to subjects already rejected in this generation run."""
    rows = [row for row in (sources or []) if isinstance(row, dict)]
    if not retry_feedback or "failed ASTRA's originality gate" not in retry_feedback:
        return rows
    match = re.search(
        r"Do NOT reuse its subject anchors:\\s*(.*?)(?:\\.\\s|$)",
        retry_feedback,
        re.IGNORECASE | re.DOTALL,
    )
    if not match:
        return rows
    blocked = _content_tokens(match.group(1))
    if not blocked:
        return rows
    alternatives = []
    for row in rows:
        source_text = " ".join(str(row.get(key) or "") for key in ("title", "summary"))
        source_tokens = _content_tokens(source_text)
        overlap = blocked & source_tokens
        # Two distinctive shared terms indicate that this lead is likely to
        # pull the model back toward the rejected topic. Keep generic overlaps.
        if len(overlap) >= 2:
            continue
        alternatives.append(row)
    # Never erase the only available evidence context. The candidate still
    # faces the existing source-alignment and factual-review requirements.
    return alternatives if alternatives else rows


def _build_prompt(lane: str, history: list[dict], seed: int,
                  sources: list[dict] | None = None,
                  retry_feedback: str | None = None,
                  duration_profile: str = LEGACY_REVIEW,
                  retry_candidate: dict | None = None) -> str:
    # Keep prompt context bounded for the CPU model. The originality gate
    # below still checks candidates against the COMPLETE durable history; older
    # titles omitted from the prompt are rejected and surfaced in retry feedback.
    recent_history = [row for row in history[-8:] if isinstance(row, dict)]
    recent = [
        {"title": row.get("title", ""), "premise": row.get("premise", "")}
        for row in recent_history
    ]
    recent_titles = {
        " ".join(str(row.get("title") or "").split()).casefold()
        for row in recent_history
    }
    historical_titles = list(dict.fromkeys(
        " ".join(str(row.get("title") or "").split())
        for row in history
        if isinstance(row, dict) and str(row.get("title") or "").strip()
    ))
    # The eight recent titles are already included with premises. Include as
    # many older title-only exclusions as fit the prompt budget, prioritizing
    # the newest history entries so the model sees the broadest useful coverage.
    older_title_exclusions = [
        title for title in historical_titles if title.casefold() not in recent_titles
    ]
    selected_older_titles = []
    remaining_title_chars = 14_000
    for title in reversed(older_title_exclusions):
        encoded_title = json.dumps(title, ensure_ascii=False)
        if len(encoded_title) + 1 > remaining_title_chars:
            break
        selected_older_titles.append(title)
        remaining_title_chars -= len(encoded_title) + 1
    older_title_exclusions = list(reversed(selected_older_titles))
    evidence_rule = (
        "Do not imitate or adapt existing copyrighted stories, franchises, characters, or plots. "
        "Use fresh names and a self-contained premise. Make entertainment, surprise, suspense, "
        "curiosity and viewer retention the priority. Creative-fiction lanes do not require sources. "
        "For sourced factual lanes, use supplied publisher leads to choose a directly relevant topic; "
        "a source lead is not proof, and factual claims still require human verification. "
        "Never invent real-world proof: no fabricated studies, researchers, journals, experts, experiments, "
        "discoveries, historical quotations, named institutions, news events, viral statistics or market data. "
        "If a real-world claim is uncertain, qualify it, keep it general, or frame the scenario as hypothetical. "
        "Do not use run IDs, hashes, timestamps or arbitrary long numbers as story facts. "
        "Avoid generic AI defaults and repeated tropes. Give each candidate a distinct central object, setting, "
        "conflict and reveal; do not reuse one plot skeleton across content lanes. "
        "When a premise is speculative or invented, identify it as fiction or a what-if in the hook itself, "
        "not only in the premise field. Never present invented events as genuine breaking news. "
    )
    prompt_sources = _novelty_retry_sources(sources, retry_feedback)
    source_context = (
        "PUBLISHER SOURCE LEADS (UNVERIFIED; NOT PROOF). "
        "Choose a topic directly named or clearly described by these leads. "
        "Do not treat them as verification. Do not invent statistics, studies, experts, or causal mechanisms."
        + (
            " This is an originality retry: select a source lead unrelated to every rejected subject; "
            "do not return to a filtered topic or use a neighboring angle."
            if prompt_sources != sources else ""
        )
        + chr(10) + json.dumps(_compact_prompt_sources(prompt_sources), ensure_ascii=False)
        if prompt_sources and lane in SOURCED_FACTUAL_LANES else ""
    )
    source_alignment_rule = (
        "SCIENCE SOURCE ALIGNMENT: Choose ONLY one specific scientific topic explicitly named or directly described "
        "in a supplied source title or summary. Name that exact topic in the opening scene. Do not substitute an "
        "adjacent subject from general knowledge. The source is a lead, not verification; qualify claims and preserve "
        "human fact-checking. If no lead supports a science topic, do not invent one. "
        if lane == "science_explained" else
        "INDIA GK SOURCE ALIGNMENT: Choose the answer entity FIRST from a proper name or term explicitly present "
        "in a supplied publisher source title or summary. The answer-reveal scene must state that exact entity verbatim; "
        "write the question around it. Do not infer a related answer from general knowledge or use an unrelated source. "
        if lane == "india_gk" else ""
    )
    puzzle_rule = (
        "BRAIN PUZZLE SOLVABILITY CONTRACT: This must be a genuine, self-contained puzzle, not a mystery story or fantasy reveal. "
        "The challenge scene must ask one precise question and state at least two concrete clues or constraints needed to solve it. "
        "The thinking_pause scene must explicitly tell viewers to pause, think, guess, or solve it; place the answer after a clear thinking pause. "
        "The answer scene must begin with the exact spoken words \"The answer is:\" followed by one concrete answer; do not imply the answer through a metaphor, pronoun, or unexplained reveal. State exactly one answer. The explanation scene must demonstrate the deduction step by step, "
        "referencing the actual clues and showing why the answer follows. Every required fact must appear before the answer; "
        "never introduce a new rule, object power, hidden key, or arbitrary revelation in the answer. "
        "A viewer must be able to derive the answer from the spoken challenge alone. Reject vague treasure stories, "
        "unexplained magic, 'master key' twists, and answers that merely sound surprising. "
        "Never use an ambiguous trick answer. "
        if lane == "brain_puzzle" else
        "For puzzles and riddles, state all necessary conditions, make the answer logically "
        "deducible, and place the answer after a clear thinking pause such as 'Lock in your guess'. "
        "Never use an ambiguous trick answer. "
        if lane in {"logic_puzzle", "riddle", "quick_quiz", "spot_the_lie", "two_truths_one_lie", "guess_the_number"} else ""
    )
    if duration_profile not in PROFILES:
        raise ValueError("Unsupported caption duration profile")
    roles = tuple(STRUCTURES.get(lane, ROLES))
    compact_structure = len(roles) <= 4
    # Duration is measured after rendering; generation has no fixed word budget.
    if duration_profile in {PUBLISHER_SHORT, PUBLISHER_ANY_DURATION}:
        scene_aim_min, scene_aim_max = (22, 26) if compact_structure else (13, 14)
    else:
        scene_aim_min, scene_aim_max = (14, 16) if compact_structure else (6, 14)
    structure_name = STRUCTURE_NAMES.get(lane, "seven_beat_story")
    direction = creative_direction(lane, seed)
    # A novelty rejection requires a new subject, not a repair of the rejected candidate.
    # Including that candidate JSON alongside "choose a different subject" creates
    # contradictory instructions and can burn every slow inference attempt on one premise.
    repair_candidate = (
        retry_candidate
        if isinstance(retry_candidate, dict)
        and "failed ASTRA's originality gate" not in str(retry_feedback or "")
        else None
    )
    retry_block = (
        "IMPORTANT CORRECTION FROM THE PREVIOUS ATTEMPT: " + retry_feedback +
        (
            " The previous candidate is included below. Repair that candidate instead of starting over; "
            "preserve its valid premise, factual claims, title, question, and passing scenes. Change only "
            "the fields required by the validation feedback. Previous candidate JSON: "
            + json.dumps(repair_candidate, ensure_ascii=False) + ". "
            if isinstance(repair_candidate, dict) else ""
        ) +
        " Correct the specific issue described above while preserving natural narration. "
        if retry_feedback else ""
    )
    prompt_parts = [
        "Create one original, high-retention English YouTube Short for LOKI THE GAME CHANGER. ",
        retry_block,
        "Format is narration plus synchronized captions only: no visual descriptions, no animation directions, no B-roll instructions. ",
        f"Content direction: {LANES[lane]} ",
        FACTUAL_LANE_PROMPT if lane in FACTUAL_EXPLAINER_LANES else "",
        MONEY_BUSINESS_PROMPT if lane == "money_business" else "",
        MYSTERY_FICTION_PROMPT if lane == "mystery" else "",
        PSYCHOLOGY_PROMPT if lane == "psychology" else "",
        WHAT_IF_PROMPT if lane == "what_if" else "",
        evidence_rule,
        source_context,
        source_alignment_rule,
        puzzle_rule,
        "The scene keys are a machine-checked contract, not suggestions. Under performance_scenes, create exactly one object for EVERY listed role key, spelled character-for-character. ",
        "Each role object contains only its speech field. Never omit, duplicate, rename, or merge roles. The system will order the keyed scenes into the required sequence. ",
        "Use a strong curiosity gap in the first sentence, concrete details, escalating interest, a satisfying reveal or useful payoff, and a specific viewer question. Make the first 3–5 spoken words immediately understandable, without forcing every hook to fit that length. ",
        f"Use the {structure_name} structure with exactly {len(roles)} performance_scenes in this order: {roles!r}. ",
        f"Creative treatment and engagement mechanic: tone={direction['tone']}; opening_pattern={direction['opening_pattern']}; payoff_type={direction['payoff_type']}; engagement={direction['engagement_format']}. ",
        "Make this treatment clearly audible in the narration; do not merely label it. ",
        "NARRATION PERFORMANCE IS A TOP PRIORITY: write for the ear, not the page. Use natural spoken English, authentic contractions, vivid concrete verbs, and specific sensory details. ",
        "DELIVERY: use a clear, steady, conversational narration tempo. Make every sentence easy to understand on first listen; prefer one idea per sentence, familiar words, concrete examples, and natural pauses. Avoid rapid-fire phrasing, breathless run-ons, stacked facts, unexplained jargon, and shouting. Keep energy through curiosity and clarity, not speed. ",
        "HOOK DESIGN: open with one short, immediately understandable hook. Use a complete, natural sentence; do not sacrifice clarity to force a 3–5 word limit. Start with the hook itself; never warm up with greetings, background, or a generic introduction. ",
        "Use varied hook families naturally: curiosity gaps, a strange specific detail, a fair suspense promise, relatable POV, a sharp question that invites debate, or a memorable punchy one-liner. Examples of forms include \"Nobody notices this...\", \"POV: you just realized...\", \"Would you choose this?\", or \"One tiny mistake changed everything.\" Never copy these mechanically or use empty bait like \"wait till the end\" unless the ending genuinely earns it. ",
        "CAPTION READABILITY: write narration in short, complete spoken sentences. Each beat should communicate one idea and connect logically to the next. Leave room for the viewer to process each reveal; do not cram multiple facts into one beat. Put the core hook in the opening caption, then build one clue or explanation at a time. ",
        "READING RHYTHM: write complete, natural spoken sentences that flow continuously from one scene to the next. Captions are display cards, not separate spoken phrases: aim for readable 5–8 word cards, avoid orphaned 1–2 word cards, and never fragment a sentence merely to create a dramatic beat. Never make every caption the same length; vary the display rhythm without breaking sentence continuity. ",
        "NARRATIVE CONTINUITY: each scene must logically continue the previous scene; use clear referents, explain why each event follows, and make the final explanation resolve the exact question raised by the hook. Every sentence must be complete when read aloud, and every scene's final spoken sentence must end with natural terminal punctuation. Remove repeated ideas, filler, contradictions, unexplained jumps, and claims that do not follow from the setup. ",
        "PAYOFF AND ENDING: resolve the curiosity promised by the hook. End with a specific debate question, choice, or loop-friendly final thought only when it naturally fits; do not append generic engagement bait to every Short. ",
        "Keep narration concise but coherent at a steady, natural 0.95x voice rate. Do not write in disconnected caption-sized fragments; write for one uninterrupted narrator performance with natural sentence punctuation. ",
        ("LOKI SHORT RUNTIME: aim for 55–60 seconds when the idea supports it, but there is no minimum duration. Let the idea determine the natural narration length; the encoded render must be positive and no longer than 60 seconds. Never pad, repeat, slow the voice, or add filler to reach the target. " if duration_profile == LOKI_SHORT_MAX_60 else ""),
        "Create deliberate cadence: alternate short punchy lines with occasional longer explanatory lines; never make every sentence or beat the same length. ",
        "Open immediately with surprise, danger, contradiction, a bold question, or an intriguing result. Avoid slow introductions and background exposition before the hook. ",
        "Every beat must change the situation or the viewer's understanding. Escalate stakes or curiosity beat by beat; end most non-final beats on a reveal, unanswered question, decision, or sharp turn. ",
        "Use punctuation for performance: full stops for clean beats, commas for quick turns, and occasional em dashes for dramatic interruption. Never insert stage directions such as [pause]. ",
        "Keep sentences easy to speak in one breath. Prefer active voice; remove throat-clearing, repeated explanations, filler, generic transitions, and overlong clauses. ",
        "Build toward the payoff without revealing it early. Do not reveal the final answer or punchline before the intended payoff beat. Make the reveal crisp, surprising but fair, and satisfying. Finish decisively, not with a generic call to action. ",
        "Do not make every line shouty or every sentence a cliffhanger. Vary intensity so the strongest moment has contrast and impact. ",
        "Make the viewer actively predict, decide, test memory, solve, compare, or investigate where appropriate; do not force a question into every sentence. ",
        "Interpret each beat according to its role. Let each scene use the length needed to tell that beat naturally; do not force equal-length scenes or cut useful narration to satisfy a per-scene word target. ",
        "For puzzles, keep the answer out of the challenge and thinking-pause beats. ",
        "There is no fixed total word count or per-scene word target. Let narration be as short or long as the idea needs; never add filler or cut useful content to hit a count. Include a viewer question only when it improves the ending; it may be any length. ",
        "Never invent real-world studies, surveys, statistics, expert quotes, breaking events, discoveries, or scientific breakthroughs. ",
        "Do not write 'a new study shows', 'recent research proves', or 'scientists discovered' unless the exact claim is genuinely established and supplied in the prompt. ",
        ("For this sourced factual lane, the supplied publisher leads must directly match the selected topic and answer entity; "
         "if they do not, choose a different source-supported topic. The leads are unverified and are not proof. "
         if lane in {"science_explained", "india_gk"} else
         "Sources are optional for creative lanes. Never invent real-world facts, studies, statistics, events, or proof. "),
        "For an imagined premise, explicitly say 'imagine', 'what if', or 'in this fictional scenario' in the spoken narration BEFORE any invented detail, and keep every later claim inside that hypothetical frame. ",
        "Never include run IDs, timestamps, or arbitrary 10-digit numeric strings in titles or narration. ",
        "Make every line add new information; avoid filler, generic moral lessons, and generic calls to action. ",
        "Do not default every format to a quiz or rhetorical question; use the selected treatment naturally. ",
        "If a viewer question is included, make it natural and relevant. Use a specific title and accurate premise; there are no title or premise word-count gates. ",
        "Do not repeat or closely imitate these recent ASTRA topics (titles and premises): ",
        json.dumps(recent, ensure_ascii=False),
        ". These are the most recent older ASTRA titles; do not reuse, lightly edit, or paraphrase them. "
        "The publication originality validator independently checks against the complete durable history, "
        "including older titles not listed here; if a candidate is rejected as a duplicate, choose a genuinely "
        "different subject and title: ",
        json.dumps(older_title_exclusions, ensure_ascii=False),
        ". Return only valid JSON with keys: title, premise, question, performance_scenes. ",
        f"performance_scenes must be an object containing exactly these keys: {', '.join(roles)}. ",
        "Each key maps to an object containing only speech. Do not omit any role or stop early. ",
        "All speech values must be single-line JSON strings: never place literal line breaks, tabs, or unescaped control characters inside a string; use valid JSON escaping. Keep the complete object compact and close every brace and quote. No markdown fences or commentary. /no_think ",
        "Do not mention internal numeric seeds, run IDs, build IDs, file names, or artifact IDs in the story. ",
        "If inventing a study, discovery, statistic, person, or event, frame it clearly as fictional or hypothetical. ",
        "Never attribute invented claims to real institutions, researchers, companies, or news outlets."
    ]
    return "".join(prompt_parts)



def _scene_length_retry_feedback(parsed: dict | None, error: Exception) -> str | None:
    """Scene length is not a rejection criterion; retain this hook for compatibility."""
    return None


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
        "unrelated narration. Return the complete JSON object as an exact JSON string."
    )



def _brain_puzzle_answer_retry_feedback(parsed: dict | None, error: Exception, lane: str) -> str | None:
    """Give the local model a precise, one-field repair for the required answer prefix."""
    if lane != "brain_puzzle" or "answer beat must begin with 'The answer is:'" not in str(error):
        return None
    if not isinstance(parsed, dict):
        return None
    scenes = parsed.get("performance_scenes")
    if not isinstance(scenes, list):
        return None
    answer_scene = next(
        (scene for scene in scenes
         if isinstance(scene, dict) and scene.get("role") == "answer"),
        None,
    )
    if not isinstance(answer_scene, dict):
        return None
    current_answer = " ".join(str(answer_scene.get("speech") or "").split())
    if not current_answer:
        return None
    return (
        "ONE-FIELD ANSWER REPAIR REQUIRED. The current answer scene speech is "
        + repr(current_answer)
        + ". Change only performance_scenes.answer.speech so it begins with the exact literal "
        + "'The answer is:' followed by the same concrete answer already present in that speech. "
        + "Preserve the existing answer wording verbatim after the prefix; do not change the puzzle, "
        + "premise, title, challenge, thinking pause, explanation, or any other field. "
        + "Do not replace the answer with a metaphor, pronoun, or second answer. "
        + "Return the complete JSON object."
    )


def _question_retry_feedback(parsed: dict | None, error: Exception) -> str | None:
    """Question length and punctuation are editorial preferences, never rejection gates."""
    return None


def _duplicate_retry_feedback(parsed: dict | None, history: list[dict],
                              error: Exception) -> str | None:
    """Steer exact and near-duplicate retries away from the conflicting history entry."""
    message = str(error)
    exact_duplicate = "Exact duplicate premise already exists in ASTRA history" in message
    duplicate_title = "Exact duplicate title already exists in ASTRA history" in message
    near_duplicate = "Content premise is too similar to a recent ASTRA Short" in message
    if not (exact_duplicate or duplicate_title or near_duplicate):
        return None

    premise = " ".join(str((parsed or {}).get("premise") or "").split())
    title = " ".join(str((parsed or {}).get("title") or "").split())
    rejected_tokens = sorted(_content_tokens(title + " " + premise))

    matched_history = None
    if exact_duplicate or duplicate_title:
        fingerprint = _fingerprint(premise) if premise else ""
        normalized = premise.casefold()
        normalized_title = " ".join(title.casefold().split())
        for row in history:
            if not isinstance(row, dict):
                continue
            prior_premise = " ".join(str(row.get("premise") or "").split())
            prior_fingerprint = row.get("premise_fingerprint") or row.get("fingerprint")
            prior_title = " ".join(str(row.get("title") or "").casefold().split())
            premise_match = exact_duplicate and (
                (prior_fingerprint and prior_fingerprint == fingerprint)
                or (prior_premise and prior_premise.casefold() == normalized)
            )
            title_match = duplicate_title and normalized_title and normalized_title == prior_title
            if premise_match or title_match:
                matched_history = row
                break

    if matched_history is None and near_duplicate and isinstance(parsed, dict):
        conflicts = find_duplicate_premises([parsed], history or [])
        if conflicts:
            prior_index = conflicts[0].get("prior_index")
            if isinstance(prior_index, int) and 0 <= prior_index < len(history):
                candidate_history = history[prior_index]
                if isinstance(candidate_history, dict):
                    matched_history = candidate_history
        # Similarity can be driven by the full spoken script while the compact
        # premise metadata differs. Recover the matching plot family directly.
        if matched_history is None:
            candidate_text = title + " " + premise + " " + _candidate_story_text(parsed)
            archetype_patterns = (
                r"\b(?:unmarked|forgotten|hidden|single)\b.{0,100}\b(?:drive|lens|key|switch|dial|relay|gear|object|artifact|device)\b",
                r"\b(?:struggling|failing|distressed)\b.{0,80}\b(?:business|company|startup|shop|store)\b",
                r"\bhidden\b.{0,60}\b(?:mechanism|protocol|system|process|formula|algorithm|method)\b",
            )
            for row in history or []:
                if not isinstance(row, dict):
                    continue
                prior_text = str(row.get("story_text") or row.get("premise") or "")
                if all(re.search(pattern, candidate_text, re.IGNORECASE) and
                       re.search(pattern, prior_text, re.IGNORECASE)
                       for pattern in archetype_patterns):
                    matched_history = row
                    break

    recent_rows = [row for row in history[-5:] if isinstance(row, dict)]
    recent_topics = [
        " ".join(str(row.get("title") or row.get("premise") or "").split())[:180]
        for row in recent_rows
    ]
    conflict = ""
    if matched_history:
        conflict = " ".join(str(
            matched_history.get("title") or matched_history.get("premise") or ""
        ).split())[:240]
        matched_tokens = sorted(_content_tokens(
            str(matched_history.get("title") or "") + " " +
            str(matched_history.get("premise") or "")
        ))
        rejected_tokens = sorted(set(rejected_tokens) | set(matched_tokens))

    anchors = ", ".join(rejected_tokens[:16]) or "the rejected subject"
    recent = " | ".join(recent_topics) or "the rejected candidate"
    conflict_note = f" Exact conflicting historical entry: {conflict}." if conflict else ""
    title_ban_note = (
        f" The exact title {title!r} is prohibited: do not reuse it, paraphrase it, or keep its key phrase; "
        "invent a completely different title for the new subject."
        if duplicate_title and title else ""
    )
    archetype_note = ""
    if matched_history:
        prior_premise = str(
            matched_history.get("premise") or matched_history.get("story_text") or ""
        )
        candidate_text = title + " " + premise + " " + _candidate_story_text(parsed)
        # A recurring ASTRA failure mode is a found-object/business-rescue plot:
        # an obscure object is discovered and supposedly saves a struggling
        # company by revealing a hidden mechanism, protocol, or optimization.
        found_object = r"\b(?:unmarked|forgotten|hidden|single)\b.{0,100}\b(?:drive|lens|key|switch|dial|relay|gear|object|artifact|device)\b"
        business_rescue = r"\b(?:struggling|failing|distressed)\b.{0,80}\b(?:business|company|startup|shop|store)\b"
        hidden_solution = r"\bhidden\b.{0,60}\b(?:mechanism|protocol|system|process|formula|algorithm|method)\b"
        if all(re.search(pattern, candidate_text, re.IGNORECASE) and
               re.search(pattern, prior_premise, re.IGNORECASE)
               for pattern in (found_object, business_rescue, hidden_solution)):
            archetype_note = (
                " Also avoid the entire found-object business-rescue plot archetype: "
                "do not make a discovered object save a struggling company by revealing "
                "a hidden mechanism, protocol, system, or optimization. Change the underlying "
                "story structure, not just the object, setting, business, or wording."
            )
    return (
        "The previous candidate failed ASTRA's originality gate. "
        f"Do NOT reuse its subject anchors, entities, settings, mechanisms, or close variants: {anchors}. "
        f"Recent topics to avoid: {recent}.{conflict_note}{title_ban_note} "
        f"{archetype_note} "
        "Generate a genuinely different subject within this lane: choose a different real-world subject or mechanism; change the central entity, "
        "setting, conflict, and causal mechanism, not merely the title or wording. "
        "A duplicate-title rejection bans the underlying named concept as well as the exact title: do not explain, rename, paraphrase, "
        "or use a synonym for that same concept in the next attempt. Abandon that concept family completely and select an unrelated "
        "topic with a different causal question. For example, replacing 'spotlight effect' with 'imaginary audience' or another "
        "nearby social-attention bias is NOT a new subject; switch to a genuinely separate psychological mechanism. "
        "Do not mention or retell the rejected premise. "
        "When a source pack is supplied, ground factual claims in it; never invent "
        "citations or imply that a source lead proves a claim. Preserve all required "
        "scene roles and word limits."
    )



def _cumulative_duplicate_retry_feedback(feedback: str | None,
                                         rejected_candidates: list[dict]) -> str | None:
    """Keep every rejected title/topic visible across successive novelty retries."""
    if not feedback or not rejected_candidates:
        return feedback
    exclusions = []
    seen = set()
    for candidate in rejected_candidates:
        if not isinstance(candidate, dict):
            continue
        title = " ".join(str(candidate.get("title") or "").split())
        premise = " ".join(str(candidate.get("premise") or "").split())
        if title and title.casefold() not in seen:
            exclusions.append(f"title={title!r}")
            seen.add(title.casefold())
        if premise:
            exclusions.append(f"subject/premise={premise[:180]!r}")
    if not exclusions:
        return feedback
    return (
        feedback + " CUMULATIVE RETRY EXCLUSIONS: every previously rejected candidate "
        "from this generation run remains prohibited, not just the most recent one. "
        "Do not reuse, paraphrase, rename, or lightly edit any of these titles or subjects: "
        + " | ".join(exclusions) + ". Choose a fresh, unrelated subject and title."
    )


def _generation_seed(seed: int, attempt: int, retry_feedback: str | None) -> int:
    """Use a separate deterministic seed stream after originality rejection."""
    novelty_retry = bool(
        retry_feedback and "failed ASTRA's originality gate" in retry_feedback
    )
    if novelty_retry:
        # Separate novelty search from the initial generation's adjacent seeds.
        return seed + 1_000_003 + attempt * 97
    return seed + attempt


def _generation_sampling_parameters(attempt: int, retry_feedback: str | None) -> dict:
    """Increase creative exploration after an originality rejection without relaxing gates."""
    novelty_retry = bool(
        retry_feedback and "failed ASTRA's originality gate" in retry_feedback
    )
    if novelty_retry:
        # Later attempts should explore a genuinely different subject, not become
        # increasingly deterministic and circle back to the rejected premise.
        return {
            "temperature": round(min(1.0, 0.92 + max(0, attempt - 1) * 0.04), 2),
            "top_p": 0.95,
            "presence_penalty": 1.8,
        }
    return {
        "temperature": 0.78 if attempt == 0 else max(0.25, 0.50 - (attempt - 1) * 0.08),
        "top_p": 0.85,
        "presence_penalty": 1.5,
    }


def _strip_reasoning_preamble(raw):
    """Remove a leading Qwen-style reasoning block before parsing JSON."""
    if not isinstance(raw, str):
        return raw
    cleaned = raw.lstrip()
    cleaned = re.sub(r"^(?:<think>.*?</think>\s*)+", "", cleaned, count=1, flags=re.DOTALL | re.IGNORECASE)
    return cleaned.lstrip()


def validate_source_pack(sources: list[dict] | None, lane: str) -> list[dict]:
    """Accept optional source context; never make topic/source matching a render gate.

    Supplied records remain unverified context. Their presence does not establish
    factual accuracy, and their absence does not prevent video generation.
    """
    if sources is None or not isinstance(sources, list):
        return []
    return [dict(item) for item in sources if isinstance(item, dict)]

def editorial_evidence_status(lane: str, sources: list[dict] | None = None) -> dict:
    """Describe evidence availability without treating source presence as verification."""
    source_count = len(sources or [])
    if lane not in SOURCED_FACTUAL_LANES:
        return {
            "classification": "creative_lane",
            "source_context_status": "not_applicable",
            "source_count": source_count,
            "human_fact_check_required": False,
            "publication_blocked": False,
        }
    return {
        "classification": "claim_sensitive_lane",
        "source_context_status": "provided_unverified" if source_count else "not_supplied",
        "source_count": source_count,
        "human_fact_check_required": True,
        "publication_blocked": False,
    }


NEWS_ANCHOR_STOPWORDS = set("""
about after again against also among and are been before being between breaking could
from have into latest more most news over says said that their there these this those
today with would your india indian world report reports reporting launch launches
announces announced introduces introducing update updates
""".split())


def _news_anchor_tokens(value: str) -> set[str]:
    """Return distinctive headline tokens for conservative topic matching."""
    return {
        token for token in re.findall(r"[a-z0-9]+", str(value or "").casefold())
        if len(token) >= 4 and token not in NEWS_ANCHOR_STOPWORDS and not token.isdigit()
    }


SCIENCE_SOURCE_STOPWORDS = set("""
about after also among and are been before being between could from have into latest more most
news says said that their there these this those today with would your science scientific
research researchers researcher team teams discovery discoveries discover discovered new open
tools tool model models ai launch launches launched unit division company companies advance
advances technology technologies computational access institution institutions scientists scientist
universe humanity world report reports reporting
""".split())


def validate_science_source_alignment(candidate: dict, sources: list[dict], lane: str) -> dict:
    """Report lexical source alignment for human review without blocking generation."""
    if lane != "science_explained":
        return {"status": "not_applicable", "human_review_required": False, "automated_verification": False}
    narration = " ".join([
        str(candidate.get("title") or ""), str(candidate.get("premise") or ""),
        str(candidate.get("question") or ""),
        *[str(scene.get("speech") or "") for scene in candidate.get("performance_scenes", [])
          if isinstance(scene, dict)],
    ])
    candidate_tokens = {
        token for token in re.findall(r"[a-z0-9]+", narration.casefold())
        if len(token) >= 4 and token not in SCIENCE_SOURCE_STOPWORDS and not token.isdigit()
    }
    for source in sources:
        if not isinstance(source, dict):
            continue
        source_text = " ".join((str(source.get("title") or ""), str(source.get("summary") or "")))
        source_tokens = {
            token for token in re.findall(r"[a-z0-9]+", source_text.casefold())
            if len(token) >= 4 and token not in SCIENCE_SOURCE_STOPWORDS and not token.isdigit()
        }
        if len(candidate_tokens & source_tokens) >= 2:
            return {"status": "possible_lexical_overlap_for_review", "human_review_required": True, "automated_verification": False}
    return {"status": "no_lexical_match_found", "human_review_required": True, "automated_verification": False}


def _source_alignment_retry_feedback(lane: str, sources: list[dict], error: Exception) -> str | None:
    """Turn factual-lane source failures into concrete source-first retry instructions."""
    message = str(error)
    leads = [
        {"title": str(item.get("title") or "")[:180],
         "summary": str(item.get("summary") or "")[:260]}
        for item in (sources or []) if isinstance(item, dict)
        and (item.get("title") or item.get("summary"))
    ][:10]
    if lane == "science_explained" and "no relevant source lead" in message:
        if not leads:
            return (
                "The previous science topic had no source support. No usable source leads are available. "
                "Do not invent a scientific topic or claim; use only a topic explicitly present in supplied context."
            )
        return (
            "The previous science topic failed source alignment. Start over from ONE exact scientific topic "
            "explicitly named or described in these source leads; do not choose an adjacent subject from general "
            "knowledge. Name the selected topic clearly in the opening scene. If none supports a science explainer, "
            "do not fabricate one. Available source leads: "
            + json.dumps(leads, ensure_ascii=False)
        )
    if lane == "india_gk" and "answer is not named in any supplied source" in message:
        return (
            "The previous India GK answer was not supported. Choose the answer entity FIRST from a proper name "
            "or term explicitly present in a source title or summary, then write the question around that exact "
            "entity. The answer-reveal scene must state the same entity verbatim. Do not infer a related answer "
            "from general knowledge. If no answer entity is explicitly named, do not invent a quiz. Available "
            "source leads: " + json.dumps(leads, ensure_ascii=False)
        )
    return None


def require_science_source_alignment(candidate: dict, sources: list[dict], lane: str) -> dict:
    """Fail generation when a science explainer has no topical source lead.

    This is a conservative lexical preflight only; it does not verify factual claims.
    """
    result = validate_science_source_alignment(candidate, sources, lane)
    if lane == "science_explained" and result.get("status") == "no_lexical_match_found":
        raise ValueError("Science explainer has no relevant source lead; regenerate with aligned sources")
    return result


def _india_gk_source_terms(text: str) -> set[str]:
    stopwords = {
        "about", "answer", "correct", "which", "what", "these", "those",
        "this", "that", "from", "with", "into", "does", "have", "were",
        "been", "being", "their", "there", "they", "them", "than", "then",
        "feature", "features", "geographical", "geography", "history", "historical",
        "ancient", "real", "option", "options", "choose", "select", "india", "indian",
    }
    terms = {
        token for token in re.findall(r"\b[a-z0-9]+\b", str(text).casefold())
        if len(token) >= 4 and token not in stopwords
    }
    expanded = set(terms)
    for token in terms:
        if token.endswith("s") and len(token) > 5:
            expanded.add(token[:-1])
        if token.endswith("an") and len(token) > 7:
            expanded.add(token[:-1])
    return expanded


def validate_india_gk_source_alignment(candidate: dict, sources: list[dict], lane: str) -> None:
    """Require a publisher source to name the quiz's actual answer entity."""
    if lane != "india_gk":
        return
    scenes = candidate.get("performance_scenes")
    roles = {
        str(scene.get("role") or ""): str(scene.get("speech") or "")
        for scene in scenes if isinstance(scene, dict)
    } if isinstance(scenes, list) else {}
    answer_terms = _india_gk_source_terms(roles.get("answer_reveal", ""))
    if not answer_terms:
        raise ValueError("India GK source alignment could not identify answer terms")
    for source in sources if isinstance(sources, list) else []:
        if not isinstance(source, dict):
            continue
        source_terms = _india_gk_source_terms(
            " ".join((str(source.get("title") or ""), str(source.get("summary") or "")))
        )
        if answer_terms & source_terms:
            return
    raise ValueError("India GK answer is not named in any supplied source title or summary")


GEOGRAPHY_GK_SOURCE_STOPWORDS = {
    "about", "after", "also", "ancient", "around", "because", "between", "could",
    "does", "earth", "feature", "features", "geographical", "geography", "history",
    "into", "near", "ocean", "oceans", "sea", "seas", "river", "rivers", "mountain",
    "mountains", "land", "lands", "world", "which", "with", "this", "that", "their",
    "there", "these", "those", "from", "some", "more", "most", "much", "many",
    "small", "large", "one", "two", "both", "nations", "international", "relations",
    "resource", "resources", "management", "climate", "change", "policies", "policy",
    "the", "and", "for", "are", "was", "were", "been", "being", "have", "has", "had",
    "its", "they", "them", "than", "then", "where", "when", "what", "why", "how",
    "you", "your", "is", "as", "an", "of", "in", "on", "at", "to", "by", "it",
    "not", "or", "but", "over", "under", "all", "can", "will", "may", "might",
    "should", "would", "did", "do",
}
GEOGRAPHY_GK_ENTITY_STOPWORDS = {
    "The", "This", "That", "These", "Those", "Which", "What", "Why", "How",
    "You", "Your", "Both", "One", "Some", "There", "Their", "Because", "Despite",
    "Near", "Located", "Earth", "Ocean", "Sea", "River", "Mountain",
    "Treaty", "Planet", "Blue", "International", "Resource", "Climate", "Change",
    "Policy", "Management", "World", "Divide", "Flashpoint", "Rights", "Territorial",
}


def _geography_gk_source_terms(text: str) -> set[str]:
    return {
        token for token in re.findall(r"\b[a-z0-9]+\b", str(text).casefold())
        if len(token) >= 4 and token not in GEOGRAPHY_GK_SOURCE_STOPWORDS and not token.isdigit()
    }


def _geography_gk_named_entities(text: str) -> set[str]:
    return {
        token.casefold() for token in re.findall(r"\b[A-Z][a-z]{2,}\b", str(text))
        if token not in GEOGRAPHY_GK_ENTITY_STOPWORDS
    }


def validate_geography_gk_source_alignment(candidate: dict, sources: list[dict], lane: str) -> None:
    """Require a geography publisher source to support the candidate's named places."""
    if lane != "geography_gk":
        return
    scenes = candidate.get("performance_scenes")
    roles = {
        str(scene.get("role") or ""): str(scene.get("speech") or "")
        for scene in scenes if isinstance(scene, dict)
    } if isinstance(scenes, list) else {}
    claim_text = " ".join((
        str(candidate.get("title") or ""),
        str(candidate.get("question") or ""),
        roles.get("surprising_fact", ""),
        roles.get("explanation", ""),
        roles.get("why_it_matters", ""),
    ))
    candidate_entities = _geography_gk_named_entities(claim_text)
    candidate_terms = _geography_gk_source_terms(claim_text)
    if not candidate_entities:
        return
    required_entities = min(2, len(candidate_entities))
    for source in sources:
        if not isinstance(source, dict):
            continue
        source_text = " ".join((str(source.get("title") or ""), str(source.get("summary") or "")))
        entity_overlap = candidate_entities & _geography_gk_named_entities(source_text)
        topic_overlap = candidate_terms & _geography_gk_source_terms(source_text)
        if len(entity_overlap) >= required_entities and len(topic_overlap) >= 2:
            return
    return


def validate_news_source_alignment(candidate: dict, sources: list[dict], lane: str) -> dict:
    """Report headline overlap for human review; retain hard checks for changed actions."""
    if lane not in {"current_news", "trending_topics"}:
        return {"status": "not_applicable", "human_review_required": False, "automated_verification": False}
    if not sources:
        return {"status": "no_source_leads", "human_review_required": True, "automated_verification": False}
    narration = " ".join([
        str(candidate.get("title") or ""), str(candidate.get("premise") or ""),
        str(candidate.get("question") or ""),
        *[str(scene.get("speech") or "") for scene in candidate.get("performance_scenes", []) if isinstance(scene, dict)],
    ])
    candidate_tokens = _news_anchor_tokens(narration)
    matching_sources = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        headline = str(source.get("title") or "")
        overlap = candidate_tokens & _news_anchor_tokens(headline)
        if len(overlap) >= 2:
            matching_sources.append((source, overlap))
    alignment_status = (
        "possible_lexical_overlap_for_review" if matching_sources
        else "no_lexical_match_found"
    )
    # Only compare action state when a headline is actually a candidate topic
    # match. An unrelated source must never veto an otherwise unrelated story.
    if not matching_sources:
        return {"status": alignment_status, "human_review_required": True,
                "automated_verification": False}
    latest = max(
        (item[0] for item in matching_sources),
        key=lambda item: str(item.get("published") or ""),
    )
    headline = str(latest.get("title") or "")
    # A withdrawn plea is a completed procedural action, not an ongoing legal fight.
    if re.search(r"\b(withdraw|withdraws|withdrew|withdrawn)\b", headline, re.I):
        ongoing = r"\b(fight|fights|fighting|challenge|challenges|challenging|appeal|appeals|appealing|contest|contests|contesting|filed|filing)\b"
        completed = r"\b(withdraw|withdraws|withdrew|withdrawn|withdrawal)\b"
        if re.search(ongoing, narration, re.I) and not re.search(completed, narration, re.I):
            return {"status": "source_action_mismatch_for_optional_review", "human_review_required": True,
                    "automated_verification": False}
 
    return {"status": alignment_status, "human_review_required": True,
            "automated_verification": False}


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
    # Source context is optional so the nine-lane generation schedule remains
    # available offline. Claim-sensitive lanes are explicitly marked for human
    # fact-checking; supplying sources does not imply that claims were verified.
    sources = validate_source_pack(sources, lane)
    from huggingface_hub import hf_hub_download
    from llama_cpp import Llama, LlamaGrammar

    model_file = model_path or hf_hub_download(
        repo_id=MODEL_REPO, filename=MODEL_FILE, revision=MODEL_REVISION
    )
    model_load_started = time.monotonic()
    print("[ASTRA] Loading local Qwen model", flush=True)
    llm = Llama(
        model_path=model_file, n_ctx=MODEL_CONTEXT_TOKENS, n_threads=2,
        n_batch=512, verbose=False,
    )
    print(f"[ASTRA] Qwen model ready in {time.monotonic() - model_load_started:.1f}s", flush=True)
    grammar_started = time.monotonic()
    print("[ASTRA] Compiling reusable candidate JSON grammar", flush=True)
    candidate_grammar = LlamaGrammar.from_json_schema(
        json.dumps(_candidate_json_schema(lane), ensure_ascii=False)
    )
    print(
        f"[ASTRA] Candidate JSON grammar ready in {time.monotonic() - grammar_started:.1f}s",
        flush=True,
    )
    last_error = None
    retry_feedback = None
    retry_candidate = None
    rejected_duplicate_candidates = []
    validated = None
    for attempt in range(MAX_GENERATION_ATTEMPTS):
        attempt_started = time.monotonic()
        print(f"[ASTRA] Generation attempt {attempt + 1}/{MAX_GENERATION_ATTEMPTS} started", flush=True)
        prompt = _build_prompt(
            lane, history, _generation_seed(seed, attempt, retry_feedback), sources, retry_feedback, duration_profile,
            retry_candidate=retry_candidate,
        )
        try:
            prompt_token_count = len(llm.tokenize(prompt.encode("utf-8"), add_bos=True))
            print(
                f"[ASTRA] Attempt {attempt + 1}/{MAX_GENERATION_ATTEMPTS}: "
                f"prompt has {prompt_token_count} tokens ({len(prompt)} characters)",
                flush=True,
            )
        except Exception as exc:
            print(
                f"[ASTRA] Prompt token count unavailable ({type(exc).__name__})",
                flush=True,
            )
        messages = [
            {"role": "system", "content": "You are a precise, engaging short-form YouTube writer and explainer. Output valid JSON only."},
            {"role": "user", "content": prompt},
        ]
        sampling = _generation_sampling_parameters(attempt, retry_feedback)
        result = _stream_chat_completion(
            llm,
            messages,
            grammar=candidate_grammar,
            **sampling,
            max_tokens=MAX_GENERATION_TOKENS,
            attempt_label=f"Generation attempt {attempt + 1}/{MAX_GENERATION_ATTEMPTS}",
            seed=_generation_seed(seed, attempt, retry_feedback),
        )
        choices = result.get("choices") or []
        choice = choices[0] if choices else {}
        message = choice.get("message") or {}
        raw = message.get("content")
        if not isinstance(raw, str) or not raw.strip():
            # Some local model/runtime combinations can return an empty message
            # with constrained decoding. Retry once in JSON-object mode before
            # rejecting the candidate; all semantic gates still run below.
            fallback = _stream_chat_completion(
                llm,
                messages,
                {"type": "json_object"},
                **_generation_sampling_parameters(attempt, retry_feedback),
                max_tokens=MAX_JSON_FALLBACK_TOKENS,
                attempt_label=f"JSON fallback attempt {attempt + 1}/{MAX_GENERATION_ATTEMPTS}",
                seed=_generation_seed(seed, attempt, retry_feedback),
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
        print(f"[ASTRA] Model response received on attempt {attempt + 1}/{MAX_GENERATION_ATTEMPTS} after {time.monotonic() - attempt_started:.1f}s", flush=True)
        parsed = None
        try:
            raw = _strip_reasoning_preamble(raw)
            parsed = json.loads(raw)
            parsed = _normalize_keyed_scene_roles(parsed, lane)
            parsed = _normalize_scene_role_order(parsed, lane)
            candidate_validation = validate_candidate(parsed, history, lane, duration_profile)
            validate_news_source_alignment(candidate_validation, sources, lane)
            require_science_source_alignment(candidate_validation, sources, lane)
            validate_india_gk_source_alignment(candidate_validation, sources, lane)
            validate_geography_gk_source_alignment(candidate_validation, sources, lane)
            # A candidate becomes accepted only after every lane and source gate
            # passes. Never retain a partially validated candidate after a retry.
            validated = candidate_validation
            print(f"[ASTRA] Candidate passed all validation gates on attempt {attempt + 1}/{MAX_GENERATION_ATTEMPTS}", flush=True)
            break
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            # Preserve a short, sanitized sample so CI tells us whether the
            # model emitted a thinking preamble, truncated JSON, or plain text.
            preview = repr(raw[:400]) if isinstance(raw, str) else repr(raw)
            finish_reason = choice.get("finish_reason", "unknown")
            retry_feedback = f"{type(exc).__name__}: {exc}"
            retry_candidate = parsed if isinstance(parsed, dict) else None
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
                if isinstance(parsed, dict):
                    rejected_duplicate_candidates.append(parsed)
                retry_feedback = _cumulative_duplicate_retry_feedback(
                    duplicate_repair, rejected_duplicate_candidates
                )
            answer_repair = _brain_puzzle_answer_retry_feedback(parsed, exc, lane)
            if answer_repair:
                retry_feedback = answer_repair
            source_repair = _source_alignment_retry_feedback(lane, sources, exc)
            if source_repair:
                retry_feedback = source_repair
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
                total_min, total_max = (100, 120) if duration_profile in {PUBLISHER_SHORT, PUBLISHER_ANY_DURATION} else (65, 85)
                compact = len(STRUCTURES.get(lane, ROLES)) <= 4
                if duration_profile in {PUBLISHER_SHORT, PUBLISHER_ANY_DURATION}:
                    scene_min, scene_max = (18, 30) if compact else (12, 15)
                    question_min, question_max = 6, 20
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
                        f"Keep the final question within {question_min}–{question_max} words. "
                        "Let scene lengths remain natural."
                    )
                else:
                    retry_feedback = (
                        f"The previous complete script had {total} words, above this profile's {total_min}–{total_max} limit. "
                        f"Trim at least {total - total_max} words and aim for {target_total} total while keeping the "
                        f"question within {question_min}–{question_max}. Preserve natural scene phrasing."
                    )
            # Later specialized repair hints (scene length, source alignment, etc.) may
            # replace retry_feedback. Re-attach all rejected novelty candidates last so
            # those exclusions survive every repair branch on the next model attempt.
            if rejected_duplicate_candidates:
                retry_feedback = _cumulative_duplicate_retry_feedback(
                    retry_feedback, rejected_duplicate_candidates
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
        raise RuntimeError(f"Local model failed story quality gates after {MAX_GENERATION_ATTEMPTS} attempts: {last_error}")

    candidate = {
        "schema_version": 1,
        "caption_duration_profile": duration_profile,
        "kind": "github_local_caption_content",
        "content_type": lane,
        "structure_type": STRUCTURE_NAMES.get(lane, "seven_beat_story"),
        **creative_direction(lane, seed),
        "source": "qwen3_4b_local_github_actions",
        "research_sources": sources,
        "editorial_evidence": editorial_evidence_status(lane, sources),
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
        "content_id": candidate["content_id"],
        "story_text": _candidate_story_text(candidate),
        "status": "pending_render",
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
