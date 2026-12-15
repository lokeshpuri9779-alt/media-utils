import unittest

from astra_v2.caption_duration_profiles import (
    LEGACY_REVIEW, PUBLISHER_SHORT, profile_for, validate_duration_profile, validate_publisher_upload_duration,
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
        for duration in (45, 50, 55, 60, 65):
            result = validate_duration_profile(candidate, duration)
            self.assertTrue(result["valid"])
            self.assertTrue(result["within_profile"])

    def test_live_publisher_upload_requires_strictly_more_than_50_and_less_than_60(self):
        candidate = {"caption_duration_profile": PUBLISHER_SHORT}
        for duration in (45.001, 49.999, 50, 60, 60.001, 64.999):
            with self.subTest(duration=duration):
                with self.assertRaisesRegex(ValueError, "outside_50_60"):
                    validate_publisher_upload_duration(candidate, duration)
        for duration in (50.001, 55, 59.999):
            with self.subTest(duration=duration):
                self.assertTrue(validate_publisher_upload_duration(candidate, duration)["within_upload_window"])

    def test_live_publisher_upload_rejects_legacy_profile(self):
        with self.assertRaisesRegex(ValueError, "requires_publisher_short"):
            validate_publisher_upload_duration({}, 55)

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
