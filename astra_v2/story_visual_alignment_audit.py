"""Conservative metadata-only narration/visual-prompt alignment audit.

This tool detects missing or repetitive authored prompts and weak literal word
overlap. It does not inspect pixels, understand synonyms, or approve/reject art.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

_STOP = frozenset({
    "a", "an", "and", "are", "as", "at", "by", "for", "from", "he",
    "her", "hers", "him", "his", "i", "in", "into", "is", "it", "its",
    "of", "on", "or", "our", "she", "that", "the", "their", "them",
    "there", "they", "this", "to", "was", "we", "were", "with", "you",
    "your",
})


def _tokens(value: str) -> set[str]:
    return {
        token for token in re.findall(r"[a-z0-9]+", str(value or "").casefold())
        if len(token) > 2 and token not in _STOP
    }


def audit_story(story: dict) -> dict:
    beats = story.get("story_beats")
    if not isinstance(beats, list) or not beats:
        raise ValueError("story_beats must be a non-empty list")

    rows = []
    prompt_seen: dict[str, int] = {}
    for index, beat in enumerate(beats, 1):
        if not isinstance(beat, dict):
            raise ValueError(f"story beat {index} must be an object")
        narration = str(beat.get("speech") or "").strip()
        prompt = str(beat.get("visual_prompt") or "").strip()
        if not narration:
            raise ValueError(f"story beat {index} is missing narration")

        narration_tokens = _tokens(narration)
        prompt_tokens = _tokens(prompt)
        overlap = (
            len(narration_tokens & prompt_tokens) / len(narration_tokens)
            if narration_tokens else 0.0
        )
        normalized_prompt = " ".join(prompt_tokens)
        repeated_from = prompt_seen.get(normalized_prompt) if normalized_prompt else None
        if normalized_prompt and repeated_from is None:
            prompt_seen[normalized_prompt] = index

        flags = []
        if not prompt:
            flags.append("missing_visual_prompt")
        elif not prompt_tokens:
            flags.append("visual_prompt_has_no_informative_terms")
        elif overlap < 0.15:
            flags.append("low_literal_narration_overlap_review")
        if repeated_from is not None:
            flags.append(f"repeated_visual_prompt_from_scene_{repeated_from:03d}")

        rows.append({
            "scene_id": f"{index:03d}",
            "narration": narration,
            "visual_prompt": prompt,
            "literal_token_overlap": round(overlap, 3),
            "flags": flags,
            "human_review_required": bool(flags),
        })

    return {
        "schema_version": 1,
        "content_id": str(story.get("content_id") or ""),
        "purpose": "metadata_only_human_review_triage",
        "semantic_alignment_verified": False,
        "pixel_content_inspected": False,
        "approved_for_publication": False,
        "scene_count": len(rows),
        "review_scene_count": sum(row["human_review_required"] for row in rows),
        "scenes": rows,
        "limitations": [
            "Literal word overlap misses synonyms and implied actions.",
            "A high overlap does not prove that the image depicts the narration.",
            "This report must never grant publication approval.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    story = json.loads(args.input.read_text(encoding="utf-8"))
    report = audit_story(story)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps({
        "scene_count": report["scene_count"],
        "review_scene_count": report["review_scene_count"],
        "approved_for_publication": False,
    }))


if __name__ == "__main__":
    main()
