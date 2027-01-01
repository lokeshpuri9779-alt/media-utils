"""Explicit, backward-compatible duration profiles for caption-only Shorts."""
from __future__ import annotations

import math

LEGACY_REVIEW = "legacy_review_28_40_v1"
PUBLISHER_SHORT = "publisher_short_50_60_v1"  # legacy identifier retained for existing signed bundles
PUBLISHER_ANY_DURATION = "publisher_any_duration_v1"
LOKI_SHORT_MAX_60 = "loki_short_max_60_v1"
# Explicit 55-60s target profile. Additive: signed profiles above are never
# mutated, so existing bundles keep validating under their original identifier.
PUBLISHER_SHORT_55_60 = "publisher_short_55_60_v1"
# Explicit 45-60s volume+retention profile. Additive/opt-in like the 55-60s
# profile above: signed/existing profiles are never mutated, and the absent-
# profile default remains LEGACY_REVIEW.
PUBLISHER_SHORT_45_60 = "publisher_short_45_60_v1"
PROFILES = {
    LEGACY_REVIEW: (28.0, 40.0, True, True),
    PUBLISHER_SHORT: (45.0, 65.0, False, False),
    PUBLISHER_SHORT_55_60: (55.0, 60.0, True, True),
    PUBLISHER_SHORT_45_60: (45.0, 60.0, True, True),
    # No minimum duration; Shorts must remain strictly below 60 seconds.
    PUBLISHER_ANY_DURATION: (0.0, 60.0, False, False),
    # LOKI Shorts: positive duration, inclusive 60-second maximum, no minimum.
    LOKI_SHORT_MAX_60: (0.0, 60.0, False, True),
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
    upper_ok = True if maximum is None else (duration <= maximum if include_maximum else duration < maximum)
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
