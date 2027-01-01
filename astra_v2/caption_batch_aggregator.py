"""Fail-closed aggregation for ASTRA caption-only batch artifacts.

Only candidates with a verified narration/caption MP4 review package enter shared
originality history. Generation alone is not a successful deliverable.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

from astra_v2.caption_duration_profiles import (
    LEGACY_REVIEW, profile_for, validate_duration_profile,
)
from astra_v2.nine_lane_planner import hook_pattern as _hook_pattern
from astra_v2.nine_lane_planner import score_candidate as _score_lane_candidate
from astra_v2.github_local_story_generator import (
    LANES,
    _fingerprint,
    accepted_unique_candidates,
    editorial_evidence_status,
    validate_candidate,
    validate_lane_content,
    validate_source_pack,
)

REQUIRED_FALSE_FLAGS = ("approved", "production_ready", "published")
MIN_VIDEO_BYTES = 1024
REQUIRED_BATCH_LANES = (
    "brain_puzzle", "science_explained", "india_gk", "money_business",
    "mystery", "geography_gk", "psychology", "what_if", "trending_topics",
)


def _read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value



def _parse_history_jsonl(text: str, source: str = "history") -> list[tuple[str, dict]]:
    """Parse every nonblank history line and require a stable story identity."""
    parsed = []
    for line_number, line in enumerate(str(text).splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{source}: corrupt JSON on line {line_number}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"{source}: line {line_number} must be a JSON object")
        premise = row.get("premise")
        if not isinstance(premise, str) or not premise.strip():
            raise ValueError(f"{source}: line {line_number} is missing a non-empty premise")
        fingerprints = [
            value for value in (row.get("fingerprint"), row.get("premise_fingerprint"))
            if value not in (None, "")
        ]
        if any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
               for value in fingerprints):
            raise ValueError(f"{source}: line {line_number} has an invalid story fingerprint")
        if len(set(fingerprints)) > 1:
            raise ValueError(f"{source}: line {line_number} has conflicting story fingerprints")
        assets = row.get("visual_asset_fingerprints", [])
        if (not isinstance(assets, list)
                or any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
                       for value in assets)
                or len(set(assets)) != len(assets)):
            raise ValueError(f"{source}: line {line_number} has invalid visual asset fingerprints")
        computed_fingerprint = _fingerprint(premise)
        if fingerprints and fingerprints[0] != computed_fingerprint:
            raise ValueError(f"{source}: line {line_number} story fingerprint does not match its premise")
        fingerprint = fingerprints[0] if fingerprints else computed_fingerprint
        parsed.append((fingerprint, row))
    return parsed


def _merge_duplicate_history_rows(left: dict, right: dict, fingerprint: str) -> dict:
    """Merge duplicate story records without silently discarding conflicting data."""
    merged = dict(left)
    for key in sorted(set(left) | set(right)):
        if key not in right:
            continue
        incoming = right[key]
        if key not in merged or merged[key] in (None, "", [], {}):
            merged[key] = incoming
            continue
        current = merged[key]
        if key == "visual_asset_fingerprints":
            if (not isinstance(current, list) or not isinstance(incoming, list)
                    or any(not isinstance(item, str) or not re.fullmatch(r"[0-9a-f]{64}", item)
                           for item in current + incoming)):
                raise ValueError(f"invalid visual asset fingerprints for {fingerprint}")
            merged[key] = sorted(set(current) | set(incoming))
            continue
        if current == incoming:
            continue
        current_empty = current in (None, "", [], {})
        incoming_empty = incoming in (None, "", [], {})
        if current_empty and incoming_empty:
            merged[key] = min((current, incoming), key=lambda value: json.dumps(value, sort_keys=True))
            continue
        if current_empty:
            merged[key] = incoming
            continue
        if incoming_empty:
            continue
        if key == "status":
            rank = {"pending_render": 0, "render_verified": 1}
            if current not in rank or incoming not in rank:
                raise ValueError(f"conflicting history status for fingerprint {fingerprint}")
            merged[key] = max((current, incoming), key=lambda value: rank[value])
            continue
        raise ValueError(f"conflicting history field {key!r} for fingerprint {fingerprint}")
    return merged


def merge_story_history_jsonl(remote_text: str, proposed_text: str) -> str:
    """Deterministically union remote and proposed history by stable story hash.

    Malformed records and incompatible duplicate records fail closed. A verified
    render upgrades a pending registration; visual asset hashes are unioned.
    """
    by_fingerprint = {}
    for source, text in (("remote history", remote_text), ("proposed history", proposed_text)):
        for fingerprint, row in _parse_history_jsonl(text, source):
            row = dict(row)
            existing = by_fingerprint.get(fingerprint)
            if existing is None:
                by_fingerprint[fingerprint] = row
            else:
                by_fingerprint[fingerprint] = _merge_duplicate_history_rows(
                    existing, row, fingerprint
                )
            canonical = by_fingerprint[fingerprint]
            canonical_fingerprint = canonical.get("fingerprint")
            premise_fingerprint = canonical.get("premise_fingerprint")
            if canonical_fingerprint not in (None, "", fingerprint):
                raise ValueError(f"conflicting fingerprint for story {fingerprint}")
            if premise_fingerprint not in (None, "", fingerprint):
                raise ValueError(f"conflicting premise fingerprint for story {fingerprint}")
            canonical["fingerprint"] = fingerprint
    return "".join(
        json.dumps(by_fingerprint[fingerprint], ensure_ascii=False, sort_keys=True) + "\n"
        for fingerprint in sorted(by_fingerprint)
    )


def merge_story_history_files(remote_path: str | Path, proposed_path: str | Path,
                              output_path: str | Path) -> int:
    """Merge two JSONL snapshots into output_path; return the unique record count."""
    remote_path = Path(remote_path)
    proposed_path = Path(proposed_path)
    output_path = Path(output_path)
    remote_text = remote_path.read_text(encoding="utf-8") if remote_path.exists() else ""
    proposed_text = proposed_path.read_text(encoding="utf-8") if proposed_path.exists() else ""
    merged = merge_story_history_jsonl(remote_text, proposed_text)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(merged, encoding="utf-8")
    return len([line for line in merged.splitlines() if line.strip()])


def probe_video_duration(video_path: Path) -> float:
    """Read actual MP4 duration; do not trust sidecar metadata alone."""
    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    if not ffprobe and not ffmpeg:
        raise ValueError("ffprobe or ffmpeg is required to verify rendered MP4 duration")
    try:
        if ffprobe:
            result = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration",
                 "-of", "json", str(video_path)],
                check=True, capture_output=True, text=True, timeout=30,
            )
            metadata = json.loads(result.stdout)
            duration = float(metadata.get("format", {}).get("duration"))
        else:
            # Bundled imageio-ffmpeg supplies ffmpeg, not ffprobe.
            # ffmpeg -i exits non-zero without an output target; parse its diagnostic.
            result = subprocess.run(
                [ffmpeg, "-hide_banner", "-i", str(video_path)],
                check=False, capture_output=True, text=True, timeout=30,
            )
            diagnostic = (result.stderr or "") + "\n" + (result.stdout or "")
            match = re.search(
                r"Duration:\s*(\d{2}):(\d{2}):(\d{2}(?:\.\d+)?)",
                diagnostic,
            )
            if not match:
                raise ValueError("ffmpeg did not report a readable video duration")
            hours, minutes, seconds = match.groups()
            duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("rendered MP4 duration could not be verified") from exc
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("rendered MP4 duration is invalid")
    return duration


def validate_rendered_package(candidate_path: Path) -> tuple[dict, dict]:
    """Return candidate and render metadata only when the full package is sound."""
    candidate = _read_json(candidate_path)
    for flag in REQUIRED_FALSE_FLAGS:
        if candidate.get(flag) is not False:
            raise ValueError(f"candidate safety flag {flag} must be false")
    if not candidate.get("premise") or not candidate.get("premise_fingerprint"):
        raise ValueError("candidate premise and fingerprint are required")

    lane = str(candidate.get("content_type") or "")
    if lane not in LANES:
        raise ValueError("candidate content_type is missing or unsupported")
    validated = validate_candidate(candidate, history=[], lane=lane,
                                      duration_profile=profile_for(candidate))
    # Recheck the lane contract and all claim-sensitive source evidence against
    # the final package. Creative lanes do not require factual source packs.
    if lane in {"brain_puzzle", "india_gk", "geography_gk"}:
        manifest = source_alignment_manifest(candidate)
    # Optional source context and lexical alignment never block a render.
    if candidate.get("premise_fingerprint") != validated["premise_fingerprint"]:
        raise ValueError("candidate premise fingerprint does not match its premise")
    if candidate.get("word_count") != validated["word_count"]:
        raise ValueError("candidate word_count does not match its validated narration")
    if candidate.get("content_id") != "rayvan-" + validated["premise_fingerprint"][:20]:
        raise ValueError("candidate content ID does not match its premise fingerprint")
    video_path = candidate_path.with_name("rayvan-short.mp4")
    review_path = candidate_path.with_name("rayvan-short.review.json")
    captions_path = candidate_path.with_name("rayvan-short.captions.json")
    if not video_path.is_file() or video_path.stat().st_size < MIN_VIDEO_BYTES:
        raise ValueError("rendered MP4 is missing or too small")
    review = _read_json(review_path)
    captions = _read_json(captions_path)

    for flag in REQUIRED_FALSE_FLAGS:
        if review.get(flag) is not False:
            raise ValueError(f"render review safety flag {flag} must be false")
    render = review.get("render")
    if not isinstance(render, dict) or render.get("quality_check") != "passed":
        raise ValueError("render review does not record a passed quality check")
    if render.get("published") is not False:
        raise ValueError("render review must explicitly confirm unpublished status")
    if Path(str(render.get("output") or "")).name != video_path.name:
        raise ValueError("render review points to a different output file")
    if review.get("candidate_id") != candidate.get("content_id"):
        raise ValueError("render review candidate ID does not match candidate")
    if render.get("resolution") != "1080x1920":
        raise ValueError("render review must confirm 1080x1920 portrait output")

    duration = captions.get("duration_seconds")
    render_duration = render.get("duration_seconds")
    duration_profile = profile_for(candidate)
    sidecar_profile = captions.get("caption_duration_profile", LEGACY_REVIEW)
    render_profile = render.get("caption_duration_profile", LEGACY_REVIEW)
    if sidecar_profile != duration_profile or render_profile != duration_profile:
        raise ValueError("candidate, render and caption duration profiles do not match")
    caption_rows = captions.get("captions")
    if captions.get("fps") != 30 or not isinstance(caption_rows, list) or not caption_rows:
        raise ValueError("caption sidecar is missing valid 30fps caption timings")
    if captions.get("burned_in") is not True or captions.get("caption_coverage_complete") is not True:
        raise ValueError("caption sidecar does not verify complete burned-in caption coverage")
    visual_namespace = captions.get("visual_asset_namespace")
    visual_fingerprints = captions.get("visual_asset_fingerprints")
    if visual_namespace != candidate.get("content_id"):
        raise ValueError("visual asset namespace does not match this Short's unique candidate identity")
    if (not isinstance(visual_fingerprints, list) or not visual_fingerprints
            or any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
                   for value in visual_fingerprints)
            or len(set(visual_fingerprints)) != len(visual_fingerprints)):
        raise ValueError("visual assets must have unique SHA-256 fingerprints for this Short")
    if len(visual_fingerprints) != len(captions.get("visual_shots") or []):
        raise ValueError("every rendered visual shot must have a recorded asset fingerprint")
    candidate["visual_asset_fingerprints"] = visual_fingerprints
    narration_text = " ".join(scene["speech"] for scene in validated["performance_scenes"])
    narration_tokens = narration_text.split()
    caption_tokens = " ".join(
        str(row.get("caption") or "") if isinstance(row, dict) else ""
        for row in caption_rows
    ).split()
    if caption_tokens != narration_tokens:
        raise ValueError("caption text does not exactly cover the rendered narration")
    expected_captioned_words = len(narration_tokens)
    captioned_words = captions.get("captioned_words")
    if (isinstance(captioned_words, bool) or not isinstance(captioned_words, int)
            or captioned_words != expected_captioned_words):
        raise ValueError("captioned word count does not match rendered narration")
    duration_check = validate_duration_profile(candidate, duration)
    if not duration_check["within_profile"]:
        raise ValueError(
            "rendered duration is outside selected profile "
            f"({duration_check['minimum_seconds']}–{duration_check['maximum_seconds']} seconds)"
        )
    actual_duration = probe_video_duration(video_path)
    if not validate_duration_profile(candidate, actual_duration)["within_profile"]:
        raise ValueError("actual MP4 duration is outside selected profile")
    if abs(actual_duration - float(duration)) > 0.25:
        raise ValueError("actual MP4 and caption durations do not match render metadata")
    if (isinstance(render_duration, bool) or not isinstance(render_duration, (int, float))
            or not math.isfinite(float(render_duration))):
        raise ValueError("render review is missing a valid duration")
    if abs(float(duration) - float(render_duration)) > 0.25:
        raise ValueError("caption and render durations do not match")
    if render.get("caption_count") != len(caption_rows):
        raise ValueError("render and caption sidecar counts do not match")
    previous_end = 0.0
    for index, row in enumerate(caption_rows, 1):
        if not isinstance(row, dict) or not str(row.get("caption") or "").strip():
            raise ValueError(f"caption {index} is missing its text")
        start, end = row.get("start"), row.get("end")
        if (isinstance(start, bool) or isinstance(end, bool)
                or not isinstance(start, (int, float)) or not isinstance(end, (int, float))
                or not math.isfinite(float(start)) or not math.isfinite(float(end))
                or start < previous_end or end <= start or end > float(duration) + 0.1):
            raise ValueError(f"caption {index} has invalid or out-of-order timing")
        previous_end = float(end)
    validate_lane_content(validated, lane)
    return candidate, {
        "video": str(video_path),
        "review": str(review_path),
        "captions": str(captions_path),
        "duration_seconds": round(float(duration), 3),
        "visual_asset_fingerprints": visual_fingerprints,
    }



_SIMILARITY_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by",
    "for", "from", "had", "has", "have", "he", "her", "his", "in",
    "into", "is", "it", "its", "of", "on", "or", "our", "she", "that",
    "the", "their", "them", "then", "there", "they", "this", "to", "was",
    "were", "when", "where", "which", "while", "who", "with", "would",
    "you", "your", "story", "short", "video", "discovers", "discovered",
}


def _premise_terms(value: str) -> set[str]:
    import re
    return {
        token for token in re.findall(r"[a-z0-9]+", str(value or "").casefold())
        if len(token) > 2 and token not in _SIMILARITY_STOPWORDS
    }


def cross_lane_similarity_diagnostics(candidates: list[dict], threshold: float = 0.55) -> list[dict]:
    """Report cross-lane premise overlap for human review; never reject a candidate."""
    if not 0.0 < threshold <= 1.0:
        raise ValueError("similarity threshold must be greater than zero and at most one")
    prepared = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        terms = _premise_terms(candidate.get("premise", ""))
        if len(terms) >= 5:
            prepared.append((str(candidate.get("content_type") or ""),
                             str(candidate.get("content_id") or ""),
                             str(candidate.get("title") or ""), terms))
    findings = []
    for index, left in enumerate(prepared):
        for right in prepared[index + 1:]:
            if not left[0] or not right[0] or left[0] == right[0]:
                continue
            union = left[3] | right[3]
            similarity = len(left[3] & right[3]) / len(union) if union else 0.0
            if similarity >= threshold:
                findings.append({
                    "lane_a": left[0], "candidate_a": left[1], "title_a": left[2],
                    "lane_b": right[0], "candidate_b": right[1], "title_b": right[2],
                    "jaccard_similarity": round(similarity, 4),
                    "threshold": threshold,
                    "classification": "advisory_cross_lane_overlap",
                    "human_review_recommended": True,
                    "publication_blocked": False,
                })
    return sorted(findings, key=lambda item: (-item["jaccard_similarity"], item["lane_a"], item["lane_b"]))



def cross_lane_title_collision_diagnostics(candidates: list[dict]) -> list[dict]:
    """Flag exact normalized title reuse across lanes for editorial review."""
    grouped: dict[str, list[dict]] = {}
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        title = " ".join(str(candidate.get("title") or "").split()).casefold()
        lane = str(candidate.get("content_type") or "").strip()
        content_id = str(candidate.get("content_id") or "")
        if len(title) < 4 or not lane:
            continue
        grouped.setdefault(title, []).append({
            "lane": lane,
            "candidate": content_id,
            "title": " ".join(str(candidate.get("title") or "").split()),
        })
    findings = []
    for entries in grouped.values():
        lanes = {entry["lane"] for entry in entries}
        if len(entries) < 2 or len(lanes) < 2:
            continue
        findings.append({
            "title": entries[0]["title"],
            "matches": sorted(entries, key=lambda item: (item["lane"], item["candidate"])),
            "classification": "advisory_cross_lane_title_collision",
            "human_review_recommended": True,
            "publication_blocked": False,
        })
    return sorted(findings, key=lambda item: item["title"].casefold())

def editorial_evidence_diagnostics(candidates: list[dict]) -> list[dict]:
    """Expose source availability and mandatory human fact-checking as advisory metadata."""
    findings = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        lane = str(candidate.get("content_type") or "")
        sources = candidate.get("research_sources")
        evidence = editorial_evidence_status(
            lane, sources if isinstance(sources, list) else []
        )
        if evidence["classification"] != "claim_sensitive_lane":
            continue
        findings.append({
            "candidate": str(candidate.get("content_id") or ""),
            "lane": lane,
            "source_context_status": evidence["source_context_status"],
            "source_count": evidence["source_count"],
            "classification": (
                "source_context_unverified"
                if evidence["source_context_status"] == "provided_unverified"
                else "missing_source_context"
            ),
            "human_fact_check_required": evidence["human_fact_check_required"],
            "publication_blocked": evidence["publication_blocked"],
        })
    return sorted(findings, key=lambda item: (item["lane"], item["candidate"]))



CLAIM_LANGUAGE_PATTERNS = {
    "research_or_discovery_claim": re.compile(
        r"\b(?:scientists?|researchers?|experts?)\s+(?:discovered|proved|confirmed|found|revealed|announced)\b"
        r"|\b(?:a|the)\s+(?:new\s+)?(?:study|experiment|survey|research)\s+(?:found|proved|revealed|confirmed)\b",
        re.IGNORECASE,
    ),
    "precise_financial_or_statistical_claim": re.compile(
        r"(?:\$|₹|£|€|¥|\b(?:USD|INR|GBP|EUR|JPY|CNY|CAD|AUD|CHF|NZD|SGD|HKD|KRW|BRL|MXN|ZAR|AED|SAR|TRY|THB|IDR|PHP|MYR|SEK|NOK|DKK|PLN|RUB|TWD|PKR|BDT|LKR|NGN|KES|Rs\.?)\s*)\s*\d[\d,.]*\s*(?:million|billion|crore|lakh|thousand)?"
        r"|(?<![\w,.])\d{1,3}(?:,\d{3})+(?:\.\d+)?\s*%(?!\d|,\d|\.\d)"
        r"|(?<![\w,.])\d+(?:\.\d+)?\s*%(?!\d|,\d|\.\d)",
        re.IGNORECASE,
    ),
    "specific_year_or_date_claim": re.compile(r"\b(?:19|20)\d{2}\b"),
    "coordinate_like_claim": re.compile(
        r"(?<![\w.])[-+]?(?:[0-8]?\d|90)\.\d{3,}\s*[,/]\s*"
        r"[-+]?(?:1[0-7]\d|180|[0-9]?\d)\.\d{3,}(?!\w|\.\d)"
    ),
}


def claim_language_diagnostics(candidates: list[dict]) -> list[dict]:
    """Flag high-risk factual-sounding language for review; never infer truth or block."""
    findings = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        lane = str(candidate.get("content_type") or "")
        if editorial_evidence_status(lane, [])["classification"] != "claim_sensitive_lane":
            continue
        scenes = candidate.get("performance_scenes")
        narration = " ".join(
            str(scene.get("speech") or "")
            for scene in scenes if isinstance(scene, dict)
        ) if isinstance(scenes, list) else ""
        text = " ".join((str(candidate.get("premise") or ""), narration))
        flags = [
            {"type": name, "match_count": len(pattern.findall(text))}
            for name, pattern in CLAIM_LANGUAGE_PATTERNS.items()
            if pattern.search(text)
        ]
        if flags:
            findings.append({
                "candidate": str(candidate.get("content_id") or ""),
                "lane": lane,
                "flags": flags,
                "classification": "claim_language_needs_review",
                "human_review_recommended": True,
                "publication_blocked": False,
            })
    return sorted(findings, key=lambda item: (item["lane"], item["candidate"]))


_SOURCE_OVERLAP_STOPWORDS = _SIMILARITY_STOPWORDS | {
    "about", "after", "again", "also", "because", "being", "between",
    "could", "during", "each", "first", "more", "most", "other", "over",
    "said", "says", "some", "such", "than", "their", "these", "those",
    "through", "under", "until", "very", "what", "will", "would",
}


def _source_overlap_terms(value: str) -> set[str]:
    return {
        token for token in re.findall(r"[a-z0-9]+", str(value or "").casefold())
        if len(token) > 2 and token not in _SOURCE_OVERLAP_STOPWORDS
    }


def _claim_requires_source_alignment(role: str, claim_text: str) -> bool:
    role = str(role or "").strip().lower()
    excluded_roles = {
        "question", "question_or_options", "curiosity_hook", "quiz_hook",
        "news_hook", "hypothetical_setup", "why_it_matters", "hook",
    }
    if role in excluded_roles or role.endswith("_hook"):
        return False
    if role == "premise" and re.match(
            r"^(imagine|suppose|what if|picture this|consider a world|in a world)\b",
            str(claim_text or "").strip(), re.IGNORECASE):
        return False
    return True


def claim_source_overlap_diagnostics(candidates: list[dict]) -> list[dict]:
    """Suggest publisher-summary passages for human review using lexical overlap only.

    This is retrieval triage, not entailment, fact-checking, or proof that a
    source supports a claim. It deliberately never marks a claim as verified.
    """
    findings = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        lane = str(candidate.get("content_type") or "")
        if editorial_evidence_status(lane, [])["classification"] != "claim_sensitive_lane":
            continue

        units = []
        premise = str(candidate.get("premise") or "")
        question = str(candidate.get("question") or "")
        for field, value in (("premise", premise), ("question", question)):
            for index, sentence in enumerate(re.split(r"(?<=[.!?])\s+", value), 1):
                sentence = " ".join(sentence.split())
                if len(_source_overlap_terms(sentence)) >= 5:
                    units.append((field, index, sentence, field))
        scenes = candidate.get("performance_scenes")
        if isinstance(scenes, list):
            for scene_index, scene in enumerate(scenes, 1):
                if not isinstance(scene, dict):
                    continue
                speech = str(scene.get("speech") or "")
                role = str(scene.get("role") or "scene")
                for sentence_index, sentence in enumerate(re.split(r"(?<=[.!?])\s+", speech), 1):
                    sentence = " ".join(sentence.split())
                    if len(_source_overlap_terms(sentence)) >= 5:
                        units.append((f"scene_{scene_index}", sentence_index, sentence, role))

        raw_sources = candidate.get("research_sources")
        sources = [source for source in raw_sources if isinstance(source, dict)] if isinstance(raw_sources, list) else []
        source_rows = []
        for source_index, source in enumerate(sources, 1):
            summary = str(source.get("summary") or "")
            summary_terms = _source_overlap_terms(summary)
            if not summary_terms:
                continue
            source_rows.append((source_index, source, summary_terms))

        candidate_id = str(candidate.get("content_id") or "")
        for field, sentence_index, sentence, role in units:
            claim_terms = _source_overlap_terms(sentence)
            ranked = []
            for source_index, source, summary_terms in source_rows:
                intersection = claim_terms & summary_terms
                union = claim_terms | summary_terms
                score = len(intersection) / len(union) if union else 0.0
                coverage = len(intersection) / len(claim_terms) if claim_terms else 0.0
                matched = score >= 0.12 and coverage >= 0.25
                ranked.append({
                    "source_index": source_index,
                    "title": str(source.get("title") or ""),
                    "url": str(source.get("url") or ""),
                    "publisher": str(source.get("publisher") or source.get("source") or ""),
                    "publisher_domain": str(source.get("publisher_domain") or ""),
                    "published": str(source.get("published") or ""),
                    "lexical_jaccard": round(score, 4),
                    "claim_term_coverage": round(coverage, 4),
                    "match_classification": (
                        "possible_lexical_overlap_for_review" if matched
                        else "weak_or_no_lexical_overlap"
                    ),
                    "verified_support": False,
                })
            ranked.sort(key=lambda item: (-item["lexical_jaccard"], -item["claim_term_coverage"], item["source_index"]))
            has_candidate = any(
                item["match_classification"] == "possible_lexical_overlap_for_review"
                for item in ranked
            )
            requires_source_alignment = _claim_requires_source_alignment(role, sentence)
            findings.append({
                "candidate": candidate_id,
                "lane": lane,
                "claim_id": f"{candidate_id}:{field}:{sentence_index}",
                "claim_location": field,
                "claim_role": role,
                "claim_text": sentence,
                "source_candidates": ranked[:2],
                "source_context_status": "provided_unverified" if sources else "not_supplied",
                "classification": "human_source_review_required",
                "human_review_required": True,
                "automated_verification": False,
                "lexical_alignment_status": (
                    "possible_overlap_for_human_review" if has_candidate
                    else "no_lexical_match_found"
                ),
                "publication_blocked": False,
            })
    return sorted(findings, key=lambda item: (item["lane"], item["candidate"], item["claim_id"]))


def source_alignment_manifest(candidate: dict) -> dict:
    """Build a hash-bound retrieval-triage manifest; never claim automated verification."""
    lane = str(candidate.get("content_type") or "") if isinstance(candidate, dict) else ""
    if editorial_evidence_status(lane, [])["classification"] != "claim_sensitive_lane":
        return {
            "method": "summary_lexical_overlap_triage_v1",
            "status": "not_applicable",
            "claims": [],
            "required_claim_ids": [],
            "factual_claim_count": 0,
            "all_factual_claims_have_candidate_source": True,
            "automated_verification": False,
            "human_review_required": False,
        }

    diagnostics = claim_source_overlap_diagnostics([candidate])
    required = [
        finding for finding in diagnostics
        if _claim_requires_source_alignment(
            finding.get("claim_role"), finding.get("claim_text"))
    ]
    all_have_candidate = bool(required) and all(
        any(
            source.get("match_classification") == "possible_lexical_overlap_for_review"
            for source in finding.get("source_candidates", [])
        )
        for finding in required
    )
    return {
        "method": "summary_lexical_overlap_triage_v1",
        "status": "candidate_source_alignment_available" if all_have_candidate else "candidate_source_alignment_missing",
        "claims": diagnostics,
        "required_claim_ids": [finding["claim_id"] for finding in required],
        "factual_claim_count": len(required),
        "all_factual_claims_have_candidate_source": all_have_candidate,
        "automated_verification": False,
        "human_review_required": True,
    }

def aggregate_batch(history_path: str | Path, batch_dir: str | Path,
                    run_id: str | int, batch_result: str,
                    expected_lanes=None) -> dict:
    # Planned-rotation runs render a 3-lane slice of the day plan;
    # completeness is judged against the planned lanes, not all nine.
    # Default preserves the legacy nine-lane contract for old callers.
    expected = tuple(expected_lanes) if expected_lanes else REQUIRED_BATCH_LANES
    unknown = [lane for lane in expected if lane not in REQUIRED_BATCH_LANES]
    if unknown or len(set(expected)) != len(expected) or not expected:
        raise ValueError(f"invalid expected_lanes: {expected!r}")
    history_path = Path(history_path)
    batch_dir = Path(batch_dir)
    history_path.parent.mkdir(parents=True, exist_ok=True)
    batch_dir.mkdir(parents=True, exist_ok=True)

    history_rows = []
    history_error = None
    if history_path.exists():
        try:
            history_rows = [
                row for _, row in _parse_history_jsonl(
                    history_path.read_text(encoding="utf-8"), str(history_path)
                )
            ]
        except (OSError, ValueError) as exc:
            # Keep lane diagnostics and the review artifact available even when
            # durable history is corrupt. Persistence remains blocked below.
            history_error = str(exc)
            history_rows = []

    candidate_paths = sorted(batch_dir.glob("**/candidate.json"))
    verified = []
    rejected = []
    package_checks = []
    lane_candidate_files = {lane: [] for lane in REQUIRED_BATCH_LANES}
    unassigned_candidate_files = []
    for path in candidate_paths:
        lane = None
        try:
            raw_candidate = _read_json(path)
            raw_lane = raw_candidate.get("content_type")
            if raw_lane in REQUIRED_BATCH_LANES:
                lane = raw_lane
        except (OSError, ValueError, json.JSONDecodeError):
            raw_candidate = None
        if lane is None:
            try:
                relative_parts = path.relative_to(batch_dir).parts[:-1]
            except ValueError:
                relative_parts = ()
            lane = next((part for part in reversed(relative_parts)
                         if part in REQUIRED_BATCH_LANES), None)
        if lane is not None:
            lane_candidate_files[lane].append(str(path))
        else:
            unassigned_candidate_files.append(str(path))
        try:
            candidate, package = validate_rendered_package(path)
            verified.append(candidate)
            package_checks.append({**package, "lane": candidate["content_type"]})
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            rejected.append({"candidate": str(path), "lane": lane, "reason": str(exc)})

    verified_lanes = [package["lane"] for package in package_checks]
    lane_counts = {lane: verified_lanes.count(lane) for lane in set(verified_lanes)}
    missing_lanes = sorted(set(expected) - set(verified_lanes))
    unexpected_lanes = sorted(set(verified_lanes) - set(expected))
    duplicate_lanes = sorted(lane for lane, count in lane_counts.items() if count > 1)
    batch_complete = (
        batch_result == "success"
        and len(candidate_paths) == len(expected)
        and len(verified) == len(expected)
        and not missing_lanes
        and not unexpected_lanes
        and not duplicate_lanes
    )
    # A generated candidate registers itself before rendering so later runs do
    # not reuse it. Exclude exactly one matching pending registration while
    # validating that same candidate; multiple registrations remain duplicates.
    pending_registration_indexes = set()
    for candidate in verified:
        matches = [
            index for index, row in enumerate(history_rows)
            if row.get("status") == "pending_render"
            and row.get("content_id") == candidate.get("content_id")
            and row.get("fingerprint") == candidate.get("premise_fingerprint")
        ]
        if len(matches) == 1:
            pending_registration_indexes.add(matches[0])
    comparison_history = [
        row for index, row in enumerate(history_rows)
        if index not in pending_registration_indexes
    ]

    # Each scheduled production cycle intentionally generates one lane.
    # Record every independently verified unique render even when the nine-lane
    # rotation is incomplete; otherwise cross-run originality history never advances.
    accepted, duplicates = accepted_unique_candidates(verified, comparison_history)
    known_visual_assets = {
        fingerprint for row in history_rows
        for fingerprint in row.get("visual_asset_fingerprints", [])
        if isinstance(fingerprint, str)
    }
    visual_asset_duplicates = []
    visually_unique = []
    for candidate in accepted:
        fingerprints = set(candidate.get("visual_asset_fingerprints") or [])
        reused = sorted(fingerprints & known_visual_assets)
        if reused:
            visual_asset_duplicates.append({
                "candidate": candidate.get("content_id", ""),
                "reused_asset_fingerprints": reused,
                "reason": "visual_asset_reused_from_story_history",
            })
            continue
        visually_unique.append(candidate)
        known_visual_assets.update(fingerprints)
    accepted = visually_unique
    cross_lane_similarity = cross_lane_similarity_diagnostics(verified)
    cross_lane_title_collisions = cross_lane_title_collision_diagnostics(verified)
    editorial_evidence = editorial_evidence_diagnostics(verified)
    claim_source_overlaps = claim_source_overlap_diagnostics(verified)
    added = [
        {
            "content_id": candidate.get("content_id", ""),
            "title": candidate.get("title", ""),
            "premise": candidate["premise"],
            "fingerprint": candidate["premise_fingerprint"],
            "story_text": " ".join([
                str(candidate.get("premise") or ""),
                *[str(scene.get("speech") or "") for scene in candidate.get("performance_scenes", [])
                  if isinstance(scene, dict)],
            ]),
            "visual_asset_fingerprints": candidate.get("visual_asset_fingerprints", []),
            # Record lane/hook so anti-repeat rotation can work in
            # production; older rows simply lack these fields.
            "lane": candidate.get("content_type"),
            "hook_pattern": _hook_pattern(candidate.get("title", ""),
                                          candidate.get("premise", "")),
        }
        for candidate in accepted
    ]
    if added and history_error is None:
        for row in added:
            matches = [
                index for index in pending_registration_indexes
                if history_rows[index].get("content_id") == row.get("content_id")
                and history_rows[index].get("fingerprint") == row.get("fingerprint")
            ]
            if len(matches) == 1:
                history_rows[matches[0]] = {**row, "status": "render_verified"}
            else:
                history_rows.append({**row, "status": "render_verified"})
        history_path.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in history_rows),
            encoding="utf-8",
        )

    lane_diagnostics = {}
    for lane in REQUIRED_BATCH_LANES:
        lane_files = lane_candidate_files[lane]
        lane_verified = lane_counts.get(lane, 0)
        lane_rejected = [item for item in rejected if item.get("lane") == lane]
        if not lane_files:
            status = "no_candidate"
            reason = "no_candidate_file_in_batch_artifacts"
        elif len(lane_files) > 1:
            status = "duplicate_candidates"
            reason = "multiple_candidate_files_for_required_lane"
        elif lane_verified:
            status = "verified"
            reason = "rendered_package_verified"
        else:
            status = "package_rejected"
            reason = "candidate_package_failed_validation"
        lane_diagnostics[lane] = {
            "status": status,
            "reason": reason,
            "candidate_files_found": len(lane_files),
            "verified_packages": lane_verified,
            "rejected_packages": lane_rejected,
        }

    report = {
        "run_id": str(run_id),
        "batch_result": batch_result,
        "candidate_files_found": len(candidate_paths),
        "rendered_packages_verified": len(verified),
        "required_lanes": list(expected),
        "verified_lanes": sorted(verified_lanes),
        "missing_lanes": missing_lanes,
        "lane_diagnostics": lane_diagnostics,
        "unassigned_candidate_files": unassigned_candidate_files,
        "unexpected_lanes": unexpected_lanes,
        "duplicate_lanes": duplicate_lanes,
        "batch_complete": batch_complete,
        "rejected_packages": rejected,
        "accepted_unique_candidates": len(accepted),
        "duplicate_candidates": duplicates,
        "visual_asset_duplicates": visual_asset_duplicates,
        "cross_lane_similarity_diagnostics": cross_lane_similarity,
        "cross_lane_similarity_is_advisory": True,
        "cross_lane_title_collisions": cross_lane_title_collisions,
        "cross_lane_title_collisions_are_advisory": True,
        "editorial_evidence_diagnostics": editorial_evidence,
        "editorial_evidence_diagnostics_are_advisory": True,
        "claim_source_overlap_diagnostics": claim_source_overlaps,
        "claim_source_overlap_diagnostics_are_advisory": True,
        "claim_language_diagnostics": claim_language_diagnostics(verified),
        "claim_language_diagnostics_are_advisory": True,
        "lane_scores": [
            _score_lane_candidate(
                {"lane": c.get("content_type"), "title": c.get("title"),
                 "premise": c.get("premise"),
                 "sources": c.get("sources") or c.get("source_pack")},
                comparison_history)
            for c in verified if c.get("content_type") in REQUIRED_BATCH_LANES
        ],
        "new_history_records": len(added),
        "verified_packages": package_checks,
        "review_only": True,
        "published": False,
        "lane_render_status": "complete" if batch_complete else "partial_or_failed",
        "history_comparison_available": history_error is None,
        "history_persistence_status": (
            "blocked_invalid_history" if history_error
            else "pending_persistence" if added
            else "no_change"
        ),
        "history_persistence_error": history_error,
        "history_merge_blocked": bool(history_error) or not bool(added),
        "history_merge_status": (
            "blocked_invalid_history" if history_error
            else "recorded_verified_unique_candidates" if added
            else "no_verified_unique_candidates_to_record"
        ),
    }
    (batch_dir / "batch-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report


def render_github_step_summary(report):
    """Render bounded, injection-safe per-lane diagnostics for GitHub Actions."""
    report = report if isinstance(report, dict) else {}
    diagnostics = report.get("lane_diagnostics")
    diagnostics = diagnostics if isinstance(diagnostics, dict) else {}
    allowed_statuses = {
        "verified", "package_rejected", "no_candidate", "duplicate_candidates",
    }

    def safe_count(value):
        return value if type(value) is int and value >= 0 else 0

    def safe_token(value, pattern, fallback="unavailable"):
        value = str(value) if isinstance(value, (str, int)) else ""
        return value if re.fullmatch(pattern, value) else fallback

    run_id = safe_token(report.get("run_id"), r"[0-9]{1,24}", "unknown")
    batch_result = safe_token(report.get("batch_result"), r"[a-z_]{1,32}", "unknown")
    batch_complete = report.get("batch_complete")
    batch_complete = batch_complete if type(batch_complete) is bool else False
    lines = [
        "## ASTRA caption batch — nine-lane diagnostics",
        "",
        f"- Run: `{run_id}`",
        f"- Batch result: `{batch_result}`",
        f"- Batch complete: `{batch_complete}`",
        "",
        "| Lane | Status | Candidate files | Verified packages | Rejected packages | Reason |",
        "|---|---|---:|---:|---:|---|",
    ]
    status_counts = {status: 0 for status in allowed_statuses}
    total_candidates = total_verified = total_rejected = 0
    for lane in REQUIRED_BATCH_LANES:
        row = diagnostics.get(lane)
        row = row if isinstance(row, dict) else {}
        status = row.get("status")
        status = status if isinstance(status, str) and status in allowed_statuses else "unknown"
        if status in status_counts:
            status_counts[status] += 1
        candidates = safe_count(row.get("candidate_files_found"))
        verified = safe_count(row.get("verified_packages"))
        rejected = row.get("rejected_packages")
        rejected_count = len(rejected) if isinstance(rejected, list) else 0
        reason = safe_token(row.get("reason"), r"[a-z0-9_]{1,80}")
        total_candidates += candidates
        total_verified += verified
        total_rejected += rejected_count
        lines.append(
            f"| `{lane}` | `{status}` | {candidates} | {verified} | "
            f"{rejected_count} | `{reason}` |"
        )
    lines.extend([
        "",
        "**Totals:** "
        f"{status_counts['verified']} verified lanes; "
        f"{status_counts['package_rejected']} rejected; "
        f"{status_counts['no_candidate']} with no candidate; "
        f"{status_counts['duplicate_candidates']} with duplicate candidates. "
        f"Files: {total_candidates}; verified packages: {total_verified}; "
        f"rejected packages: {total_rejected}.",
        "",
        "Review-only diagnostics. Human editorial review remains required; "
        "this workflow does not publish to YouTube.",
    ])
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", required=True)
    parser.add_argument("--batch-dir", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--batch-result", required=True)
    parser.add_argument("--expected-lanes", default="",
                        help="comma-separated planned lanes for this run")
    args = parser.parse_args(argv)
    expected = [l for l in args.expected_lanes.split(",") if l] or None
    report = aggregate_batch(args.history, args.batch_dir, args.run_id,
                             args.batch_result, expected_lanes=expected)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
