import unittest

from astra_v2.caption_short_pipeline import narration_from_candidate


class CaptionShortPipelineTests(unittest.TestCase):
    def candidate(self):
        return {
            "approved": False,
            "production_ready": False,
            "published": False,
            "question": "Would you have noticed the hidden clue?",
            "performance_scenes": [
                {"role": "hook", "speech": "A surprising opening."},
                {"role": "twist", "speech": "Then everything changed."},
                {"role": "payoff", "speech": "Here is the reveal."},
            ],
        }

    def test_accepts_variable_scene_count_and_arbitrary_roles(self):
        candidate = self.candidate()
        candidate["performance_scenes"].append({"role": "bonus", "speech": "One more useful detail."})
        self.assertIn("One more useful detail.", narration_from_candidate(candidate))

    def test_question_is_optional(self):
        candidate = self.candidate()
        candidate["question"] = ""
        self.assertEqual(
            narration_from_candidate(candidate),
            "A surprising opening. Then everything changed. Here is the reveal.",
        )

    def test_accepts_narration_alias(self):
        candidate = self.candidate()
        candidate["question"] = ""
        candidate["performance_scenes"] = [{"narration": "A flexible scene field."}]
        self.assertEqual(narration_from_candidate(candidate), "A flexible scene field.")

    def test_skips_scenes_without_speech_when_other_scenes_are_valid(self):
        candidate = self.candidate()
        candidate["performance_scenes"].insert(1, {"role": "visual_only"})
        self.assertIn("Then everything changed.", narration_from_candidate(candidate))

    def test_rejects_empty_narration(self):
        candidate = self.candidate()
        candidate["performance_scenes"] = [{"role": "visual_only"}]
        with self.assertRaisesRegex(ValueError, "(?i)at least one scene"):
            narration_from_candidate(candidate)

    def test_requires_all_review_only_flags_to_be_explicit_false(self):
        candidate = self.candidate()
        del candidate["published"]
        with self.assertRaisesRegex(ValueError, "published=false explicitly"):
            narration_from_candidate(candidate)

    def test_rejects_approved_candidate(self):
        candidate = self.candidate()
        candidate["approved"] = True
        with self.assertRaisesRegex(ValueError, "approved=false explicitly"):
            narration_from_candidate(candidate)


if __name__ == "__main__":
    unittest.main()
