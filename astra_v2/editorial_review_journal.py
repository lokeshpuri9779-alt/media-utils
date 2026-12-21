"""Append-only, content-bound AI editorial review audit journal.

This is an audit ledger, not an alternative publication approval system.
"""
import json
import os
from pathlib import Path

from astra_v2.editorial_approval_manifest import story_digest, review_decision
from astra_v2.causal_premise_review import causal_premise_match


def rejected_review_history(destination, limit=200):
    """Load recent substantive rejections as novelty history; ignore transient reviewer outages."""
    path = Path(destination)
    if not path.exists():
        raise FileNotFoundError(path)
    if not isinstance(limit, int) or limit < 1:
        raise ValueError("invalid_review_history_limit")
    data = json.loads(path.read_text(encoding="utf-8"))
    reviews = data.get("reviews") if isinstance(data, dict) else None
    if not isinstance(reviews, list):
        raise ValueError("invalid_review_journal")
    rejected = []
    transient_prefixes = (
        "review_failed:", "review_provider:", "reviewer_unavailable",
        "reviewer_timeout", "reviewer_rate_limited",
    )
    for entry in reviews[-limit:]:
        if not isinstance(entry, dict) or entry.get("approved") is not False:
            continue
        issues = entry.get("issues") if isinstance(entry.get("issues"), list) else []
        substantive = [str(issue) for issue in issues
                       if not str(issue).startswith(transient_prefixes)]
        if not substantive:
            continue
        snapshot = entry.get("story_snapshot") if isinstance(entry.get("story_snapshot"), dict) else {}
        record = {
            "content_id": entry.get("content_id"),
            "title": snapshot.get("title"),
            "answer": snapshot.get("answer"),
            "plot_fingerprint": snapshot.get("plot_fingerprint"),
            "plot_key": snapshot.get("plot_key"),
            "story_beats": snapshot.get("story_beats") if isinstance(snapshot.get("story_beats"), list) else [],
            "editorial_rejection_issues": substantive[:12],
        }
        rejected.append(record)
    return rejected


def record_review(story, verdict, destination, history=()):
    """Persist one assessed decision, with a single writer and atomic replacement."""
    if not isinstance(story, dict) or not isinstance(verdict, dict):
        raise ValueError("invalid_review_input")
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = []
    if path.exists():
        previous = json.loads(path.read_text(encoding="utf-8"))["reviews"]
        if not isinstance(previous, list):
            raise ValueError("invalid_review_journal")
    digest = story_digest(story)
    if any(item.get("content_id") == story.get("content_id") for item in previous):
        raise ValueError("review_identity_already_recorded")
    story_beats = story.get("story_beats") if isinstance(story.get("story_beats"), list) else []
    story_snapshot = {
        "title": story.get("title"),
        "answer": story.get("answer"),
        "plot_fingerprint": story.get("plot_fingerprint"),
        "plot_key": story.get("plot_key"),
        "story_beats": [
            {key: beat.get(key) for key in (
                "speech", "visual", "visual_prompt", "story_environment", "story_beat"
            ) if isinstance(beat, dict) and isinstance(beat.get(key), (str, int, float, bool))}
            for beat in story_beats[:24] if isinstance(beat, dict)
        ],
    }
    entry = {
        "content_id": story.get("content_id"),
        "story_sha256": digest,
        "approved": verdict.get("approved") is True,
        "issues": verdict.get("issues") or [],
        "record": verdict.get("record"),
        "causal_repeat_evidence": causal_premise_match(story, history),
        "story_snapshot": story_snapshot,
    }
    if entry["approved"]:
        if not isinstance(entry["record"], dict) or review_decision(story, entry["record"], history):
            raise ValueError("invalid_approval_manifest")
    previous.append(entry)
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix=".editorial-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump({"reviews": previous}, output, ensure_ascii=False, indent=2)
            output.flush()
            os.fsync(output.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return entry
