import unittest

from astra_v2.caption_duration_profiles import (
    LEGACY_REVIEW, PUBLISHER_SHORT, profile_for, validate_duration_profile,
)


class CaptionDurationProfileTests(unittest.TestCase):
    def test_missing_profile_is_legacy_and_inclusive(self):
        self.assertEqual(profile_for({}), LEGACY_REVIEW)
        for duration in (28, 34, 40):
            self.assertTrue(validate_duration_profile({}, duration)["valid"])
            self.assertTrue(validate_duration_profile({}, duration)["within_profile"])

    def test_publisher_profile_is_strictly_inside_50_to_60_seconds(self):
        candidate = {"caption_duration_profile": PUBLISHER_SHORT}
        for duration in (49.999, 50, 60, 60.001):
            result = validate_duration_profile(candidate, duration)
            self.assertTrue(result["valid"])
            self.assertFalse(result["within_profile"])
            self.assertFalse(result["publisher_eligible"])
        for duration in (50.001, 55, 59.999):
            result = validate_duration_profile(candidate, duration)
            self.assertTrue(result["valid"])
            self.assertTrue(result["within_profile"])
            self.assertEqual(result["minimum_seconds"], 50.0)
            self.assertEqual(result["maximum_seconds"], 60.0)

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
