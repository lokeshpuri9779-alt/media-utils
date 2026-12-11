"""Explicit, backward-compatible duration profiles for caption-only Shorts.

The legacy review lane remains 28–40 seconds. The publisher-compatible
performance-short profile is strictly 50–60 seconds. Callers must opt in by
setting caption_duration_profile on the candidate; no duration is rewritten.
"""
from __future__ import annotations

import math

LEGACY_REVIEW = "legacy_review_28_40_v1"
PUBLISHER_SHORT = "publisher_short_50_60_v1"

PROFILES = {
    LEGACY_REVIEW: (28.0, 40.0, True, True),
    PUBLISHER_SHORT: (50.0, 60.0, False, False),
}


def validate_duration_profile(candidate: dict, duration_seconds: float) -> dict:
    """Validate a measured render duration against the candidate's explicit profile."""
    if not isinstance(candidate, dict):
        raise ValueError("caption_duration_candidate_invalid")
    profile = candidate.get("caption_duration_profile", LEGACY_REVIEW)
    if profile not in PROFILES:
        raise ValueError("caption_duration_profile_unsupported")
    if (isinstance(duration_seconds, bool)
            or not isinstance(duration_seconds, (int, float))
            or not math.isfinite(float(duration_seconds))):
        raise ValueError("caption_render_duration_invalid")
    minimum, maximum, include_minimum, include_maximum = PROFILES[profile]
    duration = float(duration_seconds)
    lower_ok = duration >= minimum if include_minimum else duration > minimum
    upper_ok = duration <= maximum if include_maximum else duration < maximum
    if not (lower_ok and upper_ok):
        raise ValueError("caption_render_duration_outside_profile")
    return {
        "profile": profile,
        "duration_seconds": round(duration, 3),
        "minimum_seconds": minimum,
        "maximum_seconds": maximum,
        "minimum_inclusive": include_minimum,
        "maximum_inclusive": include_maximum,
        "valid": True,
        "production_approved": False,
        "publisher_eligible": False,
    }
