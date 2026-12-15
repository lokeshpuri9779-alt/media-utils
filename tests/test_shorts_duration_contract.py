import unittest

from astra_v2.creative import duration_within_format


class ShortsDurationContractTests(unittest.TestCase):
    def test_shorts_accept_any_positive_duration_up_to_platform_limit(self):
        for duration in (0.01, 15.0, 49.99, 50.0, 55.53, 59.99, 60.0, 120.0, 180.0):
            with self.subTest(duration=duration):
                self.assertTrue(duration_within_format(duration, "short"))
        self.assertFalse(duration_within_format(180.01, "short"))

    def test_long_form_accepts_positive_duration_up_to_platform_limit(self):
        for duration in (0.01, 59.99, 60.0, 3600.0, 3600.01, 43200.0):
            with self.subTest(duration=duration):
                self.assertTrue(duration_within_format(duration, "long"))
        self.assertFalse(duration_within_format(43200.01, "long"))

    def test_invalid_duration_is_rejected(self):
        for value in (None, "unknown", 0, -1, float("nan"), float("inf")):
            with self.subTest(value=value):
                self.assertFalse(duration_within_format(value, "short"))


if __name__ == "__main__":
    unittest.main()
