import unittest

from PIL import Image, ImageDraw

from astra_v2.scene_by_scene_frame_review import validate_midpoints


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


    def test_subject_composition_changes_scale_and_position(self):
        from astra_v2.scene_subject_composition import compose_subject_layer
        layer = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        draw.ellipse((400, 500, 680, 1000), fill=(230, 120, 50, 255))
        left = compose_subject_layer(layer, "left")
        close = compose_subject_layer(layer, "close")
        left_box = left.getchannel("A").getbbox()
        close_box = close.getchannel("A").getbbox()
        self.assertIsNotNone(left_box)
        self.assertIsNotNone(close_box)
        self.assertLess((left_box[0] + left_box[2]) / 2,
                        (close_box[0] + close_box[2]) / 2)
        self.assertGreater((close_box[2] - close_box[0]),
                           (left_box[2] - left_box[0]))


if __name__ == "__main__":
    unittest.main()
