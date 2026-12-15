import unittest
from astra_v2.creative import narration_word_count, script_duration_preflight

class ScriptDurationContractTests(unittest.TestCase):
    def story(self, count):
        base, remainder = divmod(count, 4)
        return {"content_id": "duration-test", "story_beats": [
            {"speech": " ".join(["word"] * (base + (1 if index < remainder else 0))),
             "headline": "NOT SPOKEN"} for index in range(4)]}

    def test_short_script_is_not_rejected_by_word_count(self):
        self.assertTrue(script_duration_preflight(self.story(50)))

    def test_typical_script_is_accepted(self):
        self.assertTrue(script_duration_preflight(self.story(160)))

    def test_long_script_is_not_rejected_by_word_count(self):
        self.assertTrue(script_duration_preflight(self.story(210)))

    def test_empty_narration_is_rejected(self):
        self.assertFalse(script_duration_preflight(self.story(0)))

    def test_counts_only_narration(self):
        self.assertEqual(narration_word_count(self.story(4)), 4)

if __name__ == "__main__":
    unittest.main()
