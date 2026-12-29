import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageChops
from unittest.mock import patch

from astra_v2.caption_only_renderer import (
    caption_chunks, phrase_pause_seconds, _fit_speed_to_duration, _verify_mp4_streams, _caption_sound_effects, _cinematic_scene_frame, _visual_subshot_durations,
    _write_concat_manifest, _caption_frame, _caption_emphasis_index, _final_assembly_command,
)
from astra_v2.caption_duration_profiles import PUBLISHER_ANY_DURATION, validate_duration_profile


class CaptionChunkTests(unittest.TestCase):
    def test_final_assembly_rebuilds_timestamps_and_normalizes_video_stream(self):
        command = _final_assembly_command(Path("segments.txt"), Path("narration.wav"), Path("final.mp4"))
        self.assertIn("+genpts", command)
        self.assertEqual(command[command.index("-c:v") + 1], "libx264")
        self.assertEqual(command[command.index("-preset") + 1], "veryfast")
        self.assertEqual(command[command.index("-pix_fmt") + 1], "yuv420p")
        self.assertIn("+faststart", command)

    def test_concat_manifest_writes_one_real_line_per_segment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            segments = [root / "segment-0000.mp4", root / "segment-0001.mp4"]
            manifest = root / "video-segments.txt"
            _write_concat_manifest(manifest, segments)
            expected = [f"file '{segment.as_posix()}'" for segment in segments]
            self.assertEqual(manifest.read_text(encoding="utf-8").splitlines(), expected)
            self.assertEqual(manifest.read_text(encoding="utf-8").count("\n"), 2)

    def test_visual_subshots_hold_no_longer_than_one_second(self):
        shots = _visual_subshot_durations(2.4)
        self.assertEqual(len(shots), 3)
        self.assertTrue(all(0 < value <= 1.0 for value in shots))
        self.assertAlmostEqual(sum(shots), 2.4, places=9)

    def test_visual_subshots_preserve_short_and_fractional_durations(self):
        self.assertEqual(_visual_subshot_durations(0.6), [0.6])
        shots = _visual_subshot_durations(3.05)
        self.assertTrue(all(0 < value <= 1.0 for value in shots))
        self.assertAlmostEqual(sum(shots), 3.05, places=9)

    def test_visual_subshots_reject_invalid_durations(self):
        for value in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                _visual_subshot_durations(value)

    def test_visual_frame_allocation_preserves_exact_total_frames(self):
        from astra_v2.caption_only_renderer import _allocate_visual_frame_counts
        durations = [36.792 / 52] * 52
        frames = _allocate_visual_frame_counts(durations, round(36.792 * 30))
        self.assertEqual(sum(frames), 1104)
        self.assertTrue(all(1 <= value <= 30 for value in frames))
        self.assertAlmostEqual(sum(frames) / 30, 36.8, places=6)

    def test_visual_frame_allocation_rejects_impossible_targets(self):
        from astra_v2.caption_only_renderer import _allocate_visual_frame_counts
        with self.assertRaises(ValueError):
            _allocate_visual_frame_counts([0.5, 0.5], 1)

    def test_scene_visual_context_is_stable_across_caption_chunks(self):
        from unittest.mock import patch

        calls = []

        def fake_plate(text, output, index=0, asset_namespace=""):
            calls.append(("plate", text))
            Image.new("RGBA", (1080, 1920), (0, 0, 0, 255)).save(output)

        def fake_caption(text, output, index=0):
            calls.append(("caption", text))
            Image.new("RGBA", (1080, 1920), (0, 0, 0, 0)).save(output)

        context = "The observatory lights flashed although its power cable was missing."
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "astra_v2.cinematic_caption_visuals.create_scene_plate",
                side_effect=fake_plate,
            ):
                with patch(
                    "astra_v2.cinematic_caption_visuals.create_floating_caption",
                    side_effect=fake_caption,
                ):
                    _cinematic_scene_frame(
                        "The observatory lights flashed", Path(directory) / "first.png", 1,
                        visual_context=context,
                    )
                    _cinematic_scene_frame(
                        "although its power cable was missing.", Path(directory) / "second.png", 2,
                        visual_context=context,
                    )

        self.assertEqual(
            [value for kind, value in calls if kind == "plate"], [context, context]
        )
        self.assertEqual(
            [value for kind, value in calls if kind == "caption"],
            ["The observatory lights flashed", "although its power cable was missing."],
        )

    def test_caption_position_stays_fixed_across_visual_subshots(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "visual-a.png"
            second = root / "visual-b.png"
            _cinematic_scene_frame("The observatory opens.", first, 101, caption_index=2)
            _cinematic_scene_frame("The observatory opens.", second, 102, caption_index=2)
            boxes = []
            for path in (first, second):
                with Image.open(path) as image:
                    mask = image.convert("L").crop((0, 800, 1080, 1350))
                    mask = mask.point(lambda value: 255 if value > 245 else 0)
                    boxes.append(mask.getbbox())
            self.assertEqual(boxes[0], boxes[1])

    def test_cinematic_scene_frame_composes_distinct_full_bleed_visuals(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "scene-one.png"
            second = root / "scene-two.png"
            _cinematic_scene_frame("A signal appears in the dark.", first, 1)
            _cinematic_scene_frame("The ocean answers with light.", second, 2)
            with Image.open(first) as a, Image.open(second) as b:
                self.assertEqual(a.size, (1080, 1920))
                self.assertEqual(b.size, (1080, 1920))
                self.assertEqual(a.mode, "RGB")
                self.assertEqual(b.mode, "RGB")
                self.assertIsNotNone(ImageChops.difference(a, b).getbbox())

    def test_caption_frame_is_static_vertical_image(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "caption.png"
            _caption_frame("A clean caption-only frame.", output, 0)
            with Image.open(output) as image:
                self.assertEqual(image.size, (1080, 1920))
                self.assertEqual(image.mode, "RGB")

    def test_caption_frame_uses_clean_solid_canvas_with_styled_text(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "kinetic-caption.png"
            _caption_frame("Make every word count.", output, 0)
            with Image.open(output) as image:
                self.assertNotEqual(image.getpixel((0, 0)), image.getpixel((540, 960)))
                self.assertGreater(len(image.getcolors(maxcolors=1000000) or []), 100)

    def test_caption_emphasis_skips_common_filler_words(self):
        self.assertEqual(_caption_emphasis_index(["But", "the", "door", "opened."]), 3)
        self.assertEqual(_caption_emphasis_index(["And", "then"]), 1)

    def test_caption_frame_rejects_unknown_visual_style(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "caption.png"
            with self.assertRaisesRegex(ValueError, "Unsupported caption style"):
                _caption_frame("A test phrase.", output, 0, style="unknown")

    def test_renderer_defaults_to_measured_narration_speed(self):
        import inspect
        from astra_v2.caption_only_renderer import render_caption_video
        self.assertEqual(inspect.signature(render_caption_video).parameters["speed"].default, 0.95)

    def test_renderer_accepts_varied_style_as_default(self):
        import inspect
        from astra_v2.caption_only_renderer import render_caption_video
        self.assertEqual(inspect.signature(render_caption_video).parameters["caption_style"].default, "varied")
    def test_caption_frame_renders_each_supported_style(self):
        with tempfile.TemporaryDirectory() as directory:
            for style in ("control", "kinetic", "cinematic", "editorial", "neon", "paper", "varied"):
                output = Path(directory) / f"{style}.png"
                _caption_frame("The hidden answer changed everything.", output, 0, style=style)
                with Image.open(output) as image:
                    self.assertEqual(image.size, (1080, 1920))

    def test_varied_style_rotates_distinct_visual_treatments(self):
        with tempfile.TemporaryDirectory() as directory:
            rendered = []
            for index in range(5):
                output = Path(directory) / f"varied-{index}.png"
                _caption_frame("A different visual treatment for every beat.", output, index, style="varied")
                with Image.open(output) as image:
                    rendered.append(image.tobytes())
            self.assertEqual(len(set(rendered)), 5)
    def test_splits_on_sentence_boundaries(self):
        self.assertEqual(
            caption_chunks("A short first sentence. Here is another sentence."),
            ["A short first sentence.", "Here is another sentence."],
        )

    def test_splits_at_natural_comma_pause(self):
        self.assertEqual(
            caption_chunks("The heavy metal door opened, but nobody was there."),
            ["The heavy metal door opened,", "but nobody was there."],
        )

    def test_punctuation_controls_pause_length(self):
        self.assertGreater(phrase_pause_seconds("Wait for it."), phrase_pause_seconds("First,"))
        self.assertGreater(phrase_pause_seconds("First,"), phrase_pause_seconds("And then"))
        self.assertEqual(phrase_pause_seconds("Wait for it."), 0.48)
        self.assertEqual(phrase_pause_seconds("First,"), 0.25)
        self.assertEqual(phrase_pause_seconds("And then"), 0.18)

    def test_caps_phrase_length_at_seven_words(self):
        chunks = caption_chunks("One two three four five six seven eight nine ten.")
        self.assertEqual(chunks, ["One two three four five", "six seven eight nine ten."])
        self.assertTrue(all(len(chunk.split()) <= 7 for chunk in chunks))

    def test_keeps_short_question_together(self):
        self.assertEqual(caption_chunks("Would you notice?"), ["Would you notice?"])

    def test_balances_short_trailing_caption_instead_of_orphaning_one_word(self):
        self.assertEqual(caption_chunks("One two three four five six seven eight nine."), ["One two three four five", "six seven eight nine."])

    def test_continuous_caption_timing_covers_entire_audio_without_gaps(self):
        from astra_v2.caption_only_renderer import _caption_durations
        chunks = ["The first card appears", "while narration continues.", "The final answer is clear."]
        durations = _caption_durations(chunks, 12.0)
        self.assertEqual(len(durations), len(chunks))
        self.assertTrue(all(value > 0 for value in durations))
        self.assertAlmostEqual(sum(durations), 12.0, places=6)

    def test_caption_chunks_preserve_every_word_in_order(self):
        script = "A clear opening sentence. The next sentence explains the clue. Finally the answer makes sense."
        self.assertEqual(" ".join(caption_chunks(script)).split(), script.split())
        self.assertTrue(all(len(chunk.split()) >= 3 for chunk in caption_chunks(script)))

    def test_default_voice_speed_is_slow_and_steady(self):
        import inspect
        from astra_v2.caption_only_renderer import render_caption_video
        self.assertEqual(inspect.signature(render_caption_video).parameters["speed"].default, 0.95)

    def test_speed_is_reduced_when_audio_is_too_short(self):
        self.assertLess(_fit_speed_to_duration(1.04, 24.0), 1.04)

    def test_speed_is_increased_when_audio_is_too_long(self):
        self.assertGreater(_fit_speed_to_duration(1.04, 44.0), 1.04)

    def test_speed_is_unchanged_inside_duration_contract(self):
        self.assertEqual(_fit_speed_to_duration(1.04, 34.0), 1.04)

    def test_speed_adjustment_stays_within_supported_bounds(self):
        self.assertEqual(_fit_speed_to_duration(1.04, 5.0), 0.65)
        self.assertEqual(_fit_speed_to_duration(1.04, 100.0), 2.0)
        self.assertLessEqual(_fit_speed_to_duration(1.04, 100.0), 2.0)

    def test_publisher_profile_allows_any_positive_duration_below_sixty_seconds(self):
        self.assertTrue(validate_duration_profile(
            {"caption_duration_profile": PUBLISHER_ANY_DURATION}, 27.05
        )["within_profile"])
        self.assertTrue(validate_duration_profile(
            {"caption_duration_profile": PUBLISHER_ANY_DURATION}, 59.99
        )["within_profile"])
        self.assertFalse(validate_duration_profile(
            {"caption_duration_profile": PUBLISHER_ANY_DURATION}, 60.0
        )["within_profile"])
        self.assertFalse(validate_duration_profile(
            {"caption_duration_profile": PUBLISHER_ANY_DURATION}, 0.0
        )["within_profile"])

    def test_caption_sound_effects_are_bounded_and_nonempty(self):
        track = _caption_sound_effects(1.0, [0.25, 0.5, 0.75])
        self.assertEqual(len(track), 24000)
        self.assertGreater(float(abs(track).max()), 0.0)
        self.assertLess(float(abs(track).max()), 0.05)

    def test_caption_sound_effect_track_preserves_fractional_duration_sample_count(self):
        sample_count = 950767
        track = _caption_sound_effects(sample_count / 24000, [])
        self.assertEqual(len(track), sample_count)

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
