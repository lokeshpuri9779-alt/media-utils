""""ASTRA Shorts eight-gate readiness audit; read-only and fail-closed.

This is a diagnostic tool, not a replacement for runtime publication gates.
"""
import json
import os
from pathlib import Path

GATES = (
    "ai_generation", "editorial_approval", "persistent_novelty",
    "approved_story_supply", "renderer", "video_quality",
    "youtube_publication", "performance_learning",
)


def local_qwen_runtime_enabled():
    """Return true only when the pinned local Qwen model and inference runtime are present."""
    model_path = os.getenv("ASTRA_LOCAL_QWEN_MODEL_PATH", "").strip()
    if not model_path or not Path(model_path).is_file():
        return False
    try:
        import llama_cpp  # noqa: F401
        import huggingface_hub  # noqa: F401
    except Exception:
        # Native llama.cpp libraries can fail to load because of ABI/glibc mismatch.
        return False
    return True


def assess(story=None, history=(), video_path=None, publication=None, metrics=None):
    # Match the production router: a configured free provider is the relevant
    # generation capability. The OpenAI creative module represents an
    # explicitly paid/opt-in path and must not be used for this gate.
    from astra_v2.omniroute import enabled as free_provider_enabled
    from astra_v2.story_editorial import editorial_issues
    from astra_v2.publication_quality import publication_rejection
    from astra_v2.shorts_novelty import is_near_duplicate
    from astra_v2.story_planning import planning_issues
    result = {key: {"passed": False, "reason": "not_verified"} for key in GATES}
    remote_provider_ready = free_provider_enabled()
    local_provider_ready = local_qwen_runtime_enabled()
    provider_ready = remote_provider_ready or local_provider_ready
    result["ai_generation"] = {
        "passed": provider_ready,
        "reason": (
            "free_remote_provider_enabled" if remote_provider_ready
            else "local_qwen_runtime_verified" if local_provider_ready
            else "no_free_provider_enabled_or_local_runtime_unverified"
        ),
    }
    if isinstance(story, dict):
        issues = editorial_issues(story, history)
        rejection = publication_rejection(story)
        approved = not issues and not rejection and bool(story.get("production_ready"))
        result["editorial_approval"] = {"passed": approved,
                                        "reason": "approved" if approved else
                                        ",".join(issues + ([rejection] if rejection else [])) or "not_approved"}
        result["persistent_novelty"] = {"passed": not is_near_duplicate(story, history),
                                         "reason": "unique_against_supplied_history" if not is_near_duplicate(story, history) else "duplicate"}
        result["approved_story_supply"] = {"passed": approved and not planning_issues(story),
                                            "reason": "candidate_eligible" if approved and not planning_issues(story) else "no_approved_candidate"}
        result["renderer"] = {"passed": bool(video_path and Path(video_path).is_file()),
                               "reason": "video_file_present" if video_path and Path(video_path).is_file() else "no_video_file"}
        if video_path and Path(video_path).is_file():
            try:
                from astra_v2.creative import inspect_video
                inspect_video(Path(video_path))
                result["video_quality"] = {"passed": True, "reason": "technical_media_preflight_only"}
            except Exception as exc:
                result["video_quality"]["reason"] = "media_preflight_failed:" + type(exc).__name__
    if isinstance(publication, dict) and publication.get("outcome") == "published" and publication.get("video_id"):
        result["youtube_publication"] = {"passed": True, "reason": "publication_record_supplied"}
    if isinstance(metrics, dict) and metrics.get("video_id") and metrics.get("measured_at"):
        result["performance_learning"] = {"passed": True, "reason": "metrics_record_supplied_not_learning_proof"}
    result["end_to_end_verified"] = False  # requires independently corroborated upload and QA
    return result


def _load_story_history(path):
    """Load the durable JSONL novelty history; malformed records fail closed."""
    history = []
    source = Path(path)
    if not source.is_file():
        return history
    for line_number, line in enumerate(source.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid story history JSON on line {line_number}") from exc
        if not isinstance(item, dict):
            raise ValueError(f"story history line {line_number} must be a JSON object")
        history.append(item)
    return history


def _load_optional_json(env_name):
    path = os.getenv(env_name, "").strip()
    if not path:
        return None
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{env_name} must point to a JSON object")
    return value


def main():
    story_path = os.getenv("ASTRA_AUDIT_STORY", "").strip()
    story = _load_optional_json("ASTRA_AUDIT_STORY")
    history_path = os.getenv("ASTRA_AUDIT_HISTORY", "data/story_history.jsonl")
    history = _load_story_history(history_path)
    result = assess(
        story=story,
        history=history,
        video_path=os.getenv("ASTRA_AUDIT_VIDEO"),
    )
    result["evidence_inputs"] = {
        "story_supplied": story is not None,
        "history_records_loaded": len(history),
        "video_supplied": bool(os.getenv("ASTRA_AUDIT_VIDEO")),
    }
    target = Path(os.getenv("ASTRA_AUDIT_OUTPUT", "runtime-health/production_readiness.json"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2))
    print("ASTRA_PRODUCTION_READINESS=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
