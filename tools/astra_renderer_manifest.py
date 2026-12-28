"""Build a provenance-aware manifest for an ASTRA caption Short review render."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def build(candidate_path: str, video_path: str, sources_path: str | None = None) -> dict:
    candidate_file = Path(candidate_path)
    video_file = Path(video_path)
    candidate = json.loads(candidate_file.read_text(encoding="utf-8"))
    if not video_file.is_file() or video_file.stat().st_size <= 10_000:
        raise ValueError("Rendered MP4 is missing or too small")
    for flag in ("approved", "production_ready", "published"):
        if candidate.get(flag) is not False:
            raise ValueError(f"Review manifest requires {flag}=false explicitly")
    story_id = candidate.get("content_id") or candidate.get("candidate_id") or candidate.get("id")
    if not isinstance(story_id, str) or not story_id.strip():
        raise ValueError("Candidate must have a stable story identity")
    sources = []
    if sources_path and Path(sources_path).is_file():
        loaded = json.loads(Path(sources_path).read_text(encoding="utf-8"))
        if not isinstance(loaded, list):
            raise ValueError("ASTRA research source file must contain a JSON list")
        for row in loaded:
            if not isinstance(row, dict):
                continue
            source = {
                "title": str(row.get("title") or "").strip(),
                "url": str(row.get("url") or "").strip(),
            }
            # Preserve source-attributed context from trend_source_collector.
            # The acceptance gate still requires title + HTTP(S) URL; these
            # extra fields make human provenance review useful without
            # treating RSS summaries as independently verified facts.
            for key in ("publisher", "publisher_domain", "published"):
                value = str(row.get(key) or "").strip()
                if value:
                    source[key] = value[:300]
            summary = str(row.get("summary") or "").strip()
            if summary:
                source["summary"] = summary[:500]
            sources.append(source)
    editorial = candidate.get("editorial_evidence") or {}
    classification = str(editorial.get("classification") or "")
    source_context_status = str(editorial.get("source_context_status") or "")
    human_fact_check_required = editorial.get("human_fact_check_required")
    publication_blocked = editorial.get("publication_blocked")
    # Exempt only explicitly classified non-factual creative stories.
    creative_source_exempt = (
        classification == "creative_lane"
        and source_context_status == "not_applicable"
        and human_fact_check_required is False
        and publication_blocked is False
    )
    return {
        "story_id": story_id.strip(),
        "renderer": "astra_caption_short_pipeline",
        "caption_mode": "burned_in",
        "sources": sources,
        "editorial_evidence": {
            "classification": classification,
            "source_context_status": source_context_status,
            "human_fact_check_required": human_fact_check_required,
            "publication_blocked": publication_blocked,
        },
        "source_policy": "creative_nonfactual_exempt" if creative_source_exempt else "required",
        "artifact_sha256": hashlib.sha256(video_file.read_bytes()).hexdigest(),
        "review_only": True,
        "production_ready": False,
        "published": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--video", required=True)
    parser.add_argument("--sources")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    manifest = build(args.candidate, args.video, args.sources)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"story_id": manifest["story_id"], "source_count": len(manifest["sources"]),
                      "artifact_sha256": manifest["artifact_sha256"]}, indent=2))


if __name__ == "__main__":
    main()
