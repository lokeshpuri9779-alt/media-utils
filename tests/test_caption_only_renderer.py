import unittest
from pathlib import Path
from unittest.mock import patch

from astra_v2.caption_only_renderer import (\n    caption_chunks, caption_qa_report, _fit_speed_to_duration, _verify_mp4_streams,\n)


class CaptionChunkTests(unittest.TestCase):
    def test_splits_on_sentence_boundaries(self):
        self.assertEqual(
            caption_chunks("A short first sentence. Here is another sentence."),
            ["A short first sentence.", "Here is another sentence."],
        )

    def test_caps_phrase_length(self):
        chunks = caption_chunks("One two three four five six seven eight nine ten.")
        self.assertEqual(chunks, ["One two three four five six", "seven eight nine ten."])
        self.assertTrue(all(len(chunk.split()) <= 6 for chunk in chunks))

    def test_keeps_short_question_together(self):
        self.assertEqual(caption_chunks("Would you notice?"), ["Would you notice?"])

    def test_speed_is_reduced_when_audio_is_too_short(self):
        self.assertLess(_fit_speed_to_duration(1.04, 24.0), 1.04)

    def test_speed_is_increased_when_audio_is_too_long(self):
        self.assertGreater(_fit_speed_to_duration(1.04, 70.0), 1.04)

    def test_speed_is_unchanged_inside_duration_contract(self):
        self.assertEqual(_fit_speed_to_duration(1.04, 55.0), 1.04)

    def test_strict_duration_boundaries_trigger_speed_correction(self):
        self.assertLess(_fit_speed_to_duration(1.04, 50.0), 1.04)
        self.assertGreater(_fit_speed_to_duration(1.04, 60.0), 1.04)


    def test_speed_adjustment_stays_within_supported_bounds(self):
        self.assertEqual(_fit_speed_to_duration(1.04, 5.0), 0.75)
        self.assertEqual(_fit_speed_to_duration(1.04, 100.0), 1.25)

    def test_caption_qa_requires_exact_narration_coverage_and_rendered_overlay_per_phrase(self):
        narration = "Every spoken word appears in these readable captions."
        chunks = caption_chunks(narration)
        report = caption_qa_report(
            narration, chunks, rendered_segment_count=len(chunks), video_verified=True
        )
        self.assertEqual(report["status"], "pass")
        self.assertTrue(report["burned_in"])
        self.assertEqual(report["covered_scenes"], report["scene_count"])
        self.assertEqual(report["covered_words"], len(narration.split()))
        self.assertEqual(report["caption_phrases"], len(chunks))

    def test_caption_qa_rejects_missing_or_reordered_words(self):
        report = caption_qa_report(
            "Every spoken word must remain present.",
            ["Every spoken word remains present."],
            rendered_segment_count=1,
            video_verified=True,
        )
        self.assertEqual(report["status"], "fail")
        self.assertFalse(report["burned_in"])
        self.assertEqual(report["covered_words"], 0)
        self.assertEqual(
            report["failures"][0]["reason"],
            "caption_words_do_not_exactly_cover_narration",
        )

    def test_caption_qa_rejects_missing_overlay_segment_or_unverified_video(self):
        report = caption_qa_report(
            "One phrase must have one rendered segment.",
            ["One phrase must have one rendered segment."],
            rendered_segment_count=0,
            video_verified=False,
        )
        self.assertEqual(report["status"], "fail")
        self.assertFalse(report["burned_in"])
        self.assertEqual(report["covered_scenes"], 0)

    def test_mp4_verification_requires_both_video_and_audio_streams(self):
        with patch("astra_v2.caption_only_renderer.get_ffmpeg_exe", return_value="ffmpeg"), \
             patch("astra_v2.caption_only_renderer.subprocess.run") as run:
            _verify_mp4_streams(Path("sample.mp4"))
        command = run.call_args.args[0]
        self.assertIn("0:v:0", command)
        self.assertIn("0:a:0", command)
        self.assertTrue(run.call_args.kwargs["check"])

    def test_empty_input(self):
        self.assertEqual(caption_chunks("   "), [])


if __name__ == "__main__":
    unittest.main()
