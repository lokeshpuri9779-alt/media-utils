import unittest

from astra_v2.creative import duration_within_format


class ShortsDurationContractTests(unittest.TestCase):
    def test_shorts_are_strictly_over_50_and_under_60_seconds(self):
        self.assertFalse(duration_within_format(50.0, "short"))
        self.assertTrue(duration_within_format(50.01, "short"))
        self.assertTrue(duration_within_format(55.53, "short"))
        self.assertTrue(duration_within_format(59.99, "short"))
        self.assertFalse(duration_within_format(60.0, "short"))
        self.assertFalse(duration_within_format(49.99, "short"))

    def test_long_form_keeps_existing_duration_range(self):
        self.assertFalse(duration_within_format(59.99, "long"))
        self.assertTrue(duration_within_format(60.0, "long"))
        self.assertTrue(duration_within_format(3600.0, "long"))
        self.assertFalse(duration_within_format(3600.01, "long"))

    def test_invalid_duration_is_rejected(self):
        for value in (None, "unknown", float("nan")):
            with self.subTest(value=value):
                self.assertFalse(duration_within_format(value, "short"))


if __name__ == "__main__":
    unittest.main()
