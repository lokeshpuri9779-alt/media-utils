import unittest

from astra_v2.caption_duration_profiles import (
    LEGACY_REVIEW, PUBLISHER_SHORT, PUBLISHER_ANY_DURATION, LOKI_SHORT_TARGET,
    profile_for, validate_duration_profile,
)


class CaptionDurationProfileTests(unittest.TestCase):
    def test_missing_profile_is_legacy_and_inclusive(self):
        self.assertEqual(profile_for({}), LEGACY_REVIEW)
        for duration in (28, 34, 40):
            self.assertTrue(validate_duration_profile({}, duration)["valid"])
            self.assertTrue(validate_duration_profile({}, duration)["within_profile"])

    def test_publisher_profile_is_explicit_and_strict(self):
        candidate = {"caption_duration_profile": PUBLISHER_SHORT}
        for duration in (44.999, 65.001):
            result = validate_duration_profile(candidate, duration)
            self.assertTrue(result["valid"])
            self.assertFalse(result["within_profile"])
            self.assertFalse(result["publisher_eligible"])
        self.assertIsNone(result["maximum_seconds"])
        for duration in (45, 50, 55, 60, 65):
            result = validate_duration_profile(candidate, duration)
            self.assertTrue(result["valid"])
            self.assertTrue(result["within_profile"])

    def test_publisher_any_duration_has_no_short_length_band(self):
        candidate = {"caption_duration_profile": PUBLISHER_ANY_DURATION}
        for duration in (0.01, 35, 60, 180, 3600, 1_000_000_000_000):
            result = validate_duration_profile(candidate, duration)
            self.assertTrue(result["within_profile"])
            self.assertFalse(result["publisher_eligible"])

    def test_loki_production_target_requires_55_to_under_60_seconds(self):
        candidate = {"caption_duration_profile": LOKI_SHORT_TARGET}
        for duration in (54.999, 60, 60.001):
            result = validate_duration_profile(candidate, duration)
            self.assertFalse(result["within_profile"])
            self.assertFalse(result["publisher_eligible"])
        for duration in (55, 57.5, 59.999):
            result = validate_duration_profile(candidate, duration)
            self.assertTrue(result["within_profile"])
            self.assertFalse(result["production_approved"])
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
