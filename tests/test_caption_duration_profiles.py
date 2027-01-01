import unittest

from astra_v2.caption_duration_profiles import (
    LEGACY_REVIEW, PUBLISHER_SHORT, PUBLISHER_SHORT_55_60,
    PUBLISHER_ANY_DURATION, LOKI_SHORT_MAX_60,
    profile_for, validate_duration_profile,
)


class CaptionDurationProfileTests(unittest.TestCase):
    def test_missing_profile_is_legacy_and_inclusive(self):
        self.assertEqual(profile_for({}), LEGACY_REVIEW)
        for duration in (28, 34, 40):
            self.assertTrue(validate_duration_profile({}, duration)["valid"])
            self.assertTrue(validate_duration_profile({}, duration)["within_profile"])

    def test_publisher_profile_is_explicit_and_strict(self):
        # Signed legacy identifier: exclusive (45, 65) bounds. Existing signed
        # bundles validate under this identifier, so it must not be mutated;
        # the 55-60s target lives in its own profile below.
        candidate = {"caption_duration_profile": PUBLISHER_SHORT}
        for duration in (44.999, 45, 65, 65.001):
            result = validate_duration_profile(candidate, duration)
            self.assertTrue(result["valid"])
            self.assertFalse(result["within_profile"])
            self.assertFalse(result["publisher_eligible"])
        self.assertEqual(result["maximum_seconds"], 65.0)
        for duration in (45.001, 50, 55, 60, 64.999):
            result = validate_duration_profile(candidate, duration)
            self.assertTrue(result["valid"])
            self.assertTrue(result["within_profile"])

    def test_publisher_short_55_60_target_profile_is_inclusive(self):
        candidate = {"caption_duration_profile": PUBLISHER_SHORT_55_60}
        for duration in (55, 57.5, 60):
            result = validate_duration_profile(candidate, duration)
            self.assertTrue(result["within_profile"])
            self.assertFalse(result["production_approved"])
            self.assertFalse(result["publisher_eligible"])
        for duration in (0, 54.999, 60.001, 65):
            result = validate_duration_profile(candidate, duration)
            self.assertFalse(result["within_profile"])

    def test_publisher_any_duration_has_no_minimum_but_stays_under_60(self):
        candidate = {"caption_duration_profile": PUBLISHER_ANY_DURATION}
        for duration in (0.001, 1, 35, 59.999):
            result = validate_duration_profile(candidate, duration)
            self.assertTrue(result["within_profile"])
            self.assertFalse(result["publisher_eligible"])
        for duration in (60, 60.001, 180):
            self.assertFalse(validate_duration_profile(candidate, duration)["within_profile"])

    def test_loki_shorts_have_no_minimum_and_inclusive_60_second_ceiling(self):
        candidate = {"caption_duration_profile": LOKI_SHORT_MAX_60}
        for duration in (0.001, 0.1, 1, 5, 15, 35, 59.999, 60):
            result = validate_duration_profile(candidate, duration)
            self.assertTrue(result["within_profile"])
            self.assertFalse(result["production_approved"])
            self.assertFalse(result["publisher_eligible"])
        for duration in (0, -0.001, 60.001, 180):
            result = validate_duration_profile(candidate, duration)
            self.assertFalse(result["within_profile"])
            self.assertFalse(result["publisher_eligible"])

    def test_unknown_profile_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "unsupported"):
            validate_duration_profile({"caption_duration_profile": "unknown"}, 55)

    def test_boolean_and_nonfinite_durations_rejected(self):
        candidate = {}
        for value in (True, float("nan"), float("inf"), "34"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_duration_profile(candidate, value)

    def test_validation_never_approves_or_enables_publishing(self):
        result = validate_duration_profile({}, 34)
        self.assertFalse(result["production_approved"])
        self.assertFalse(result["publisher_eligible"])


if __name__ == "__main__":
    unittest.main()
