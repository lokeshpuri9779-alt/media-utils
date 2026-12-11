"""Tests for explicit caption duration profiles."""
import unittest

from astra_v2.caption_duration_profiles import (
    LEGACY_REVIEW, PUBLISHER_SHORT, validate_duration_profile,
)


class CaptionDurationProfileTests(unittest.TestCase):
    def test_legacy_profile_remains_28_to_40_inclusive(self):
        for value in (28.0, 34.0, 40.0):
            self.assertTrue(validate_duration_profile({}, value)["valid"])
        for value in (27.99, 40.01):
            with self.assertRaisesRegex(ValueError, "outside_profile"):
                validate_duration_profile({}, value)

    def test_publisher_profile_is_strictly_between_50_and_60(self):
        candidate = {"caption_duration_profile": PUBLISHER_SHORT}
        for value in (50.0, 60.0, 49.99, 60.01):
            with self.assertRaisesRegex(ValueError, "outside_profile"):
                validate_duration_profile(candidate, value)
        result = validate_duration_profile(candidate, 55.0)
        self.assertEqual(result["profile"], PUBLISHER_SHORT)
        self.assertFalse(result["production_approved"])
        self.assertFalse(result["publisher_eligible"])

    def test_legacy_is_the_default_for_existing_candidates(self):
        result = validate_duration_profile({"content_type": "science"}, 35.0)
        self.assertEqual(result["profile"], LEGACY_REVIEW)

    def test_unknown_profile_and_invalid_duration_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "unsupported"):
            validate_duration_profile({"caption_duration_profile": "auto"}, 35.0)
        for value in (True, float("nan"), float("inf"), "35"):
            with self.assertRaisesRegex(ValueError, "duration_invalid"):
                validate_duration_profile({}, value)


if __name__ == "__main__":
    unittest.main()
