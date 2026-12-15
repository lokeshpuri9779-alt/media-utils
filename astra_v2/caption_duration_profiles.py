"""Explicit, backward-compatible duration profiles for caption-only Shorts."""
from __future__ import annotations

import math

LEGACY_REVIEW = "legacy_review_28_40_v1"
PUBLISHER_SHORT = "publisher_short_50_60_v1"
PROFILES = {
    LEGACY_REVIEW: (28.0, 40.0, True, True),
    PUBLISHER_SHORT: (45.0, 65.0, False, False),
}


def profile_for(candidate: dict) -> str:
    if not isinstance(candidate, dict):
        raise ValueError("caption_duration_candidate_invalid")
    profile = candidate.get("caption_duration_profile", LEGACY_REVIEW)
    if not isinstance(profile, str) or profile not in PROFILES:
        raise ValueError("caption_duration_profile_unsupported")
    return profile


def validate_duration_profile(candidate: dict, duration_seconds: float) -> dict:
    """Validate measured duration; absent profile means legacy, never publisher."""
    profile = profile_for(candidate)
    if (isinstance(duration_seconds, bool)
            or not isinstance(duration_seconds, (int, float))
            or not math.isfinite(float(duration_seconds))):
        raise ValueError("caption_render_duration_invalid")
    minimum, maximum, include_minimum, include_maximum = PROFILES[profile]
    duration = float(duration_seconds)
    lower_ok = duration >= minimum if include_minimum else duration > minimum
    upper_ok = duration <= maximum if include_maximum else duration < maximum
    within_profile = lower_ok and upper_ok
    return {
        "profile": profile,
        "duration_seconds": round(duration, 3),
        "within_profile": within_profile,
        "minimum_seconds": minimum,
        "maximum_seconds": maximum,
        "minimum_inclusive": include_minimum,
        "maximum_inclusive": include_maximum,
        "valid": True,
        "production_approved": False,
        "publisher_eligible": False,
    }

PUBLISHER_UPLOAD_MIN_SECONDS = 50.0
PUBLISHER_UPLOAD_MAX_SECONDS = 60.0


def validate_publisher_upload_duration(candidate: dict, duration_seconds: float) -> dict:
    """Enforce the live publisher's strict >50s and <60s upload contract."""
    profile = profile_for(candidate)
    if profile != PUBLISHER_SHORT:
        raise ValueError("caption_publisher_upload_requires_publisher_short_profile")
    result = validate_duration_profile(candidate, duration_seconds)
    duration = float(duration_seconds)
    if not (PUBLISHER_UPLOAD_MIN_SECONDS < duration < PUBLISHER_UPLOAD_MAX_SECONDS):
        raise ValueError("caption_publisher_upload_duration_outside_50_60")
    return {**result, "within_upload_window": True}
