"""Deterministic scene direction for the CPU-only Pillow duo renderer.

Narrated locations drive a SMALL set of different illustrated environments.
No network/media calls, no new engine, no overlays in caption/headline regions.
"""
from __future__ import annotations

import hashlib
import math
import re
from functools import lru_cache

GROUND_TOP = 1180

SCENE_CUES = (
    # Handheld books, pages and curtains are objects, not locations. Never
    # change the whole set to a library just because a character holds a book.
    ("lighthouse", r"\b(?:lighthouse|light tower|beacon tower)\b"),
    ("castle", r"\b(?:castle|fortress|keep|ramparts)\b"),
    ("snowfield", r"\b(?:snowfield|glacier|frozen plain|ice field|snow(?:y|[- ]covered)?|winter|icy|frost|frozen)\b"),
    ("island", r"\b(?:island|atoll|tropical isle)\b"),
    ("space", r"\b(?:outer space|in space|spaceship|space station|orbit)\b"),
    ("laboratory", r"\b(?:laboratory|lab|science lab)\b"),
    ("underwater", r"\b(?:underwater|ocean floor|sea floor|coral reef)\b"),
    ("mountain", r"\b(?:mountain peak|high mountains|mountain pass|summit)\b"),
    ("cave", r"\b(?:cave entrance|cave interior|inside the cave)\b"),
    ("observatory", r"\b(?:observatory|telescope|planetarium|astronomer)\b"),
    ("city", r"\b(?:city|downtown|skyscrapers?|city streets?)\b"),
    ("railway", r"\b(?:railway|railroad|train station|locomotive|rail tracks?)\b"),
    ("museum", r"\b(?:museum|gallery|exhibit|exhibition)\b"),
    ("workshop", r"\b(?:workshop|factory|forge|repair shop|mechanical room)\b"),
    ("cavern", r"\b(?:cave|cavern|underground|echo vault|crystal chamber)\b"),
    ("mangrove", r"\b(?:mangrove|swamp|wetland|marsh|bayou)\b"),
    ("desert", r"\b(?:desert|dunes?|oasis|sandstorm|arid)\b"),
    ("library", r"\b(?:library|bookshelf|shelves|bookcase|reading room)\b"),
    ("harbor", r"\b(?:harbor|harbour|pier|dock|seawall|fishing boats?)\b"),
    # Water, floating objects and tides are not sufficient evidence of a
    # location change: a village fountain or a floating gift must not teleport
    # the cast to a river. Require an actual water-body location cue.
    ("river", r"\b(?:river|stream|pond|creek|canal|lake|inlet|riverbank|river bank|lakeshore)\b"),
    # A flower carried through a village should not teleport the cast into a
    # garden; only location-specific terms select that illustrated set.
    ("garden", r"\b(?:garden|flowerbed|greenhouse|botanical garden)\b"),
    ("village", r"\b(?:village|market|fountain|square|festival|picnic|street|stall)\b"),
    ("meadow", r"\b(?:meadow|field|grassland|flat clearing)\b"),
    ("hill", r"\b(?:hillside|hill|rocky|rocks?|winding path|ridge|mountain|slope)\b"),
    ("winter", r"\b(?:winter|snow|icy|frost|frozen)\b"),
    ("night", r"\b(?:night|moon|stars?|dark|midnight|shadow)\b"),
    ("forest", r"\b(?:forest|woodland|woods|trees?|leaves|branch|oak)\b"),
)


def story_setting(shot):
    """Honor the compositor's resolved scene, then infer only if unresolved.

    Studio resolves per-shot locations once with the shared scene taxonomy.
    Re-scanning the narration here with this module's smaller cue list could
    override that result (e.g. an observatory mentioned before a city setting),
    making the visible Pillow stage contradict the selected background asset.
    """
    direct = str(shot.get("story_environment") or "").lower().strip()
    text = " ".join(str(shot.get(k) or "") for k in
                    ("speech", "visual_prompt", "headline")).lower()
    # Prefer the resolved scene when the narration itself contains that cue,
    # even if another place is mentioned earlier. If it does not, preserve the
    # established rule that an explicitly narrated location beats a fallback
    # story environment (e.g. "in a library" beats a harbor opening setting).
    direct_pattern = next((pattern for key, pattern in SCENE_CUES if key == direct), None)
    if direct_pattern and re.search(direct_pattern, text):
        return direct
    return _cached_scene_setting(text, direct)

@lru_cache(maxsize=2048)
def _cached_scene_setting(text,direct):
    # Explicitly spoken locations outrank the storyboard suggestion (e.g.
    # "in a library" beats an earlier harbor setting). Handheld objects are
    # intentionally excluded from SCENE_CUES so they cannot cause set swaps.
    for name,pattern in SCENE_CUES:
        if re.search(pattern,text):
            return name
    # No explicit setting in the line: maintain the authored location rather
    # than injecting the default forest every time a character says "book".
    return direct if direct in {key for key,_ in SCENE_CUES} else "meadow"

def _text_seed(shot):
    # Preserve scenery positions, sky decorations and landmarks across beats.
    # Narration and headlines change every beat; they must NOT reseed scenery.
    source = str(shot.get("story_visual_seed") or "").strip()
    if not source:
        source = " ".join(str(shot.get(k) or "") for k in ("speech", "headline"))