import unittest
from PIL import Image, ImageDraw

from astra_v2.scene_by_scene_frame_review import validate_midpoints
from astra_v2.scene_visual_repetition import visual_repetition_report


class SceneBySceneFrameReviewTests(unittest.TestCase):
    def test_accepts_ordered_midpoints_for_all_scene_beats(self):
        values = [0.5, 1.25, 2.75, 4.0]
        self.assertEqual(validate_midpoints(values, 5.0), values)

    def test_rejects_empty_or_more_than_24_scenes(self):
        with self.assertRaises(ValueError):
            validate_midpoints([], 10)
        with self.assertRaises(ValueError):
            validate_midpoints([float(i) for i in range(25)], 30)

    def test_rejects_duplicate_or_unsorted_midpoints(self):
        for values in ([1, 1], [2, 1]):
            with self.assertRaises(ValueError):
                validate_midpoints(values, 5)

    def test_rejects_out_of_range_and_nonfinite_times(self):
        for values in ([5], [-0.1], [float("nan")], [float("inf")]):
            with self.assertRaises(ValueError):
                validate_midpoints(values, 5)

    def test_rejects_invalid_duration(self):
        with self.assertRaises(ValueError):
            validate_midpoints([1], 0)

    def test_flags_reused_scene_compositions(self):
        frame = Image.new("RGB", (320, 568), (20, 30, 40))
        draw = ImageDraw.Draw(frame)
        draw.ellipse((90, 150, 230, 360), fill=(230, 120, 50))
        report = visual_repetition_report([frame.copy(), frame.copy(), frame.copy()])
        self.assertTrue(report["repetition_detected"])
        self.assertEqual(report["unique_visual_ratio"], 0.0)
        self.assertEqual(len(report["repeated_scene_pairs"]), 3)
        self.assertFalse(report["publication_approval"])

    def test_does_not_flag_visually_distinct_compositions(self):
        first = Image.new("RGB", (320, 568), (30, 30, 30))
        second = Image.new("RGB", (320, 568), (30, 30, 30))
        draw = ImageDraw.Draw(second)
        for x in range(40, 280, 30):
            draw.line((x, 130, x, 430), fill=(235, 235, 235), width=12)
        report = visual_repetition_report([first, second])
        self.assertFalse(report["repetition_detected"])
        self.assertEqual(report["unique_visual_ratio"], 1.0)


if __name__ == "__main__":
    unittest.main()
