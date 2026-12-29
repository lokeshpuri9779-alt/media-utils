from __future__ import annotations

"""Per-channel bounded learning memory for Astra."""

from copy import deepcopy
from datetime import datetime, timezone

from channel_state import canonical_channel_key, channel_key
from distribution import distribution_state
from evolution import evolution_state, optimization_policy


def _belongs(entry: dict, key: str) -> bool:
    stamped = str(entry.get("channel_key") or "").strip().lower()
    if not stamped:
        # Legacy unstamped history belongs to the original unified RAYVAN profile.
        return key == "rayvan"
    try:
        return canonical_channel_key(stamped) == key
    except RuntimeError:
        return False


def channel_dataset(data: dict, key: str | None = None) -> dict:
    key = canonical_channel_key(key or channel_key())
    scoped = deepcopy(data)
    scoped["videos"] = {
        video_id: entry for video_id, entry in (data.get("videos") or {}).items()
        if _belongs(entry, key)
    }
    return scoped


def build_channel_memory(data: dict, key: str | None = None) -> dict:
    key = canonical_channel_key(key or channel_key())
    scoped = channel_dataset(data, key)
    evolution = evolution_state(scoped)
    scoped["evolution"] = evolution
    policy = optimization_policy(scoped)
    distribution = distribution_state(scoped)

    genres = {}
    for entry in scoped.get("videos", {}).values():
        genre = str(entry.get("genre") or "unknown")
        genres[genre] = genres.get(genre, 0) + 1

    return {
        "channel_key": key,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "video_count": len(scoped.get("videos", {})),
        "genre_counts": genres,
        "evolution": evolution,
        "optimization_policy": policy,
        "distribution": distribution,
        "guardrails": {
            "cross_channel_training": False,
            "owner_excluded_samples_respected": True,
            "bounded_learning_only": True,
        },
    }


def refresh_channel_memory(data: dict, key: str | None = None) -> dict:
    key = canonical_channel_key(key or channel_key())
    memory = build_channel_memory(data, key)
    data.setdefault("channel_memories", {})[key] = memory
    # Existing ranking code consumes these top-level views. Mirror only the
    # active channel's bounded state to keep backward compatibility.
    data["evolution"] = memory["evolution"]
    data["optimization_policy"] = memory["optimization_policy"]
    return memory


def active_memory(data: dict) -> dict:
    key = channel_key()
    existing = (data.get("channel_memories") or {}).get(key)
    return existing if isinstance(existing, dict) else build_channel_memory(data, key)
