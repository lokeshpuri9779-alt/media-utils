from __future__ import annotations

import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CHANNELS_PATH = ROOT / "channels.json"


def canonical_channel_key(value: str | None = None) -> str:
    data = json.loads(CHANNELS_PATH.read_text(encoding="utf-8"))
    requested = (value if value is not None else os.environ.get("ASTRA_CHANNEL") or "rayvan").strip().lower()
    aliases = data.get("aliases") or {}
    key = aliases.get(requested, requested)
    if key not in (data.get("channels") or {}):
        raise RuntimeError(f"Unknown ASTRA_CHANNEL profile: {requested}")
    return key


def channel_key() -> str:
    return canonical_channel_key()


def profile() -> dict:
    data = json.loads(CHANNELS_PATH.read_text(encoding="utf-8"))
    requested = (os.environ.get("ASTRA_CHANNEL") or "rayvan").strip().lower()
    key = (data.get("aliases") or {}).get(requested, requested)
    selected = (data.get("channels") or {}).get(key)
    if not selected:
        raise RuntimeError(f"Unknown ASTRA_CHANNEL profile: {requested}")
    return dict(selected, key=key, requested_key=requested)


def namespace() -> str:
    raw = str(profile().get("state_namespace") or channel_key())
    safe = re.sub(r"[^a-z0-9_-]+", "-", raw.lower()).strip("-")
    if not safe:
        raise RuntimeError("Invalid channel state namespace")
    return safe


def state_dir() -> Path:
    path = ROOT / "state" / namespace()
    path.mkdir(parents=True, exist_ok=True)
    return path


def path(name: str) -> Path:
    if Path(name).name != name:
        raise ValueError("State filename must be a basename")
    return state_dir() / name


def migrate_legacy(name: str) -> Path:
    destination = path(name)
    legacy = ROOT / name
    if not destination.exists() and legacy.exists() and channel_key() == "rayvan":
        destination.write_bytes(legacy.read_bytes())
    return destination
